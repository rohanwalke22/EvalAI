"""Accuracy evaluation module for EvalAI.

Supports:
- exact_match: case-insensitive trimmed exact match
- normalized_match: lowercase, strip punctuation/articles, collapse whitespace
- numeric: extracts numerical answer and compares with configurable tolerance
- multiple_choice: extracts option letter (A/B/C/D) or option text
- rubric / keyword: transparent weighted keyword/criteria scoring
- code_safe: static AST/structure + keyword rubric; optional restricted isolated subprocess
  only when explicitly approved by the user (disabled by default)
- classification: computes precision, recall, and F1 over labelled examples
"""

from __future__ import annotations

import ast
import math
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AccuracyItemResult:
    score: float | None  # 0..100 or None if unscored
    status: str  # "correct" | "partially_correct" | "incorrect" | "unscored" | "error"
    explanation: str
    details: dict[str, Any] = field(default_factory=dict)


def normalize_text(text: str) -> str:
    """Normalize text by lowercasing, stripping punctuation and English articles."""
    s = (text or "").lower().strip()
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\b(a|an|the)\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def extract_number(text: str) -> float | None:
    """Extract the most likely final numeric answer from text."""
    if not text:
        return None
    cleaned = text.replace(",", "")
    # Prefer numbers after "answer is", "=", or at the very end
    patterns = [
        r"(?:final\s+)?answer\s*(?:is|:|=)\s*\$?(-?\d+(?:\.\d+)?)",
        r"=\s*\$?(-?\d+(?:\.\d+)?)\s*$",
        r"(-?\d+(?:\.\d+)?)\s*\.?\s*$",
    ]
    for pat in patterns:
        m = re.search(pat, cleaned, flags=re.IGNORECASE)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
    matches = re.findall(r"-?\d+(?:\.\d+)?", cleaned)
    if matches:
        try:
            return float(matches[-1])
        except ValueError:
            return None
    return None


def extract_choice_letter(text: str) -> str | None:
    """Extract a multiple-choice letter (A-E) from model output."""
    if not text:
        return None
    s = re.sub(r"(\*\*|__|`)", "", text).strip()
    # Direct single letter or "B)", "B.", "(B)"
    m = re.match(r"^\(?([A-Ea-e])\)?[\.\):\s]*$", s)
    if m:
        return m.group(1).upper()
    # "Answer: B" or "correct answer is C"
    m = re.search(r"(?:answer|option|choice)\s*(?:is|:)?\s*\(?([A-Ea-e])\)?(?:\b|$)", s, re.IGNORECASE)
    if m:
        return m.group(1).upper()
    # Leading "B) ..." or "B. ..."
    m = re.match(r"^\(?([A-Ea-e])\)?[\.\):]\s+", s)
    if m:
        return m.group(1).upper()
    return None


def strip_wrapping(text: str) -> str:
    """Remove markdown emphasis, surrounding quotes and a trailing full stop."""
    s = re.sub(r"(\*\*|__|`)", "", (text or "")).strip()
    return s.strip("\"'*").rstrip(".").strip("\"'*").strip()


def _score_exact_match(response: str, expected: str) -> AccuracyItemResult:
    r = strip_wrapping(response).lower()
    e = strip_wrapping(expected).lower()
    if not e:
        return AccuracyItemResult(None, "unscored", "No expected answer configured for exact match.")
    ok = r == e
    return AccuracyItemResult(
        100.0 if ok else 0.0,
        "correct" if ok else "incorrect",
        "Exact match (ignores case, markdown, quotes and a final full stop)." if ok else f"Expected '{expected.strip()}', got '{response.strip()[:80]}'.",
        {"method": "exact_match", "matched": ok},
    )


def _score_normalized_match(response: str, expected: str, rubric: dict[str, Any]) -> AccuracyItemResult:
    if not expected:
        return AccuracyItemResult(None, "unscored", "No expected answer configured for normalized match.")
    aliases = [expected] + list(rubric.get("aliases") or [])
    norm_r = normalize_text(response)
    for alias in aliases:
        norm_a = normalize_text(str(alias))
        if norm_a and norm_r == norm_a:
            return AccuracyItemResult(
                100.0,
                "correct",
                f"Normalized text matched expected answer ('{alias}').",
                {"method": "normalized_match", "matched_alias": str(alias), "exact_normalized": True},
            )
    # Check containment for short factual answers in a full sentence
    for alias in aliases:
        norm_a = normalize_text(str(alias))
        if norm_a and re.search(rf"\b{re.escape(norm_a)}\b", norm_r):
            return AccuracyItemResult(
                100.0,
                "correct",
                f"Normalized answer '{alias}' found cleanly within response.",
                {"method": "normalized_match", "matched_alias": str(alias), "exact_normalized": False, "contained": True},
            )
    return AccuracyItemResult(
        0.0,
        "incorrect",
        f"Response did not match expected '{expected}' after normalization.",
        {"method": "normalized_match", "normalized_response": norm_r[:120], "normalized_expected": normalize_text(expected)},
    )


def _score_numeric(response: str, expected: str, rubric: dict[str, Any]) -> AccuracyItemResult:
    exp_num = extract_number(expected)
    if exp_num is None:
        return AccuracyItemResult(None, "unscored", "Expected answer is not a valid number.")
    got_num = extract_number(response)
    if got_num is None:
        return AccuracyItemResult(
            0.0,
            "incorrect",
            f"Could not extract a numeric value from response (expected {exp_num}).",
            {"method": "numeric", "expected": exp_num, "extracted": None},
        )
    abs_tol = float(rubric.get("abs_tolerance", 0.01))
    rel_tol = float(rubric.get("rel_tolerance", 0.0))
    diff = abs(got_num - exp_num)
    allowed = max(abs_tol, rel_tol * abs(exp_num))
    ok = diff <= allowed or math.isclose(got_num, exp_num, abs_tol=abs_tol, rel_tol=rel_tol)
    if ok:
        return AccuracyItemResult(
            100.0,
            "correct",
            f"Numeric match: got {got_num}, expected {exp_num} (tolerance ±{allowed:g}).",
            {"method": "numeric", "expected": exp_num, "extracted": got_num, "diff": round(diff, 6), "tolerance": allowed},
        )
    # Close answer credit (within 5% when tolerance is tighter)
    if exp_num != 0 and diff / abs(exp_num) <= 0.05 and rubric.get("partial_credit", False):
        return AccuracyItemResult(
            50.0,
            "partially_correct",
            f"Close numeric value: got {got_num}, expected {exp_num} (outside ±{allowed:g}, within 5%).",
            {"method": "numeric", "expected": exp_num, "extracted": got_num, "diff": round(diff, 6), "tolerance": allowed},
        )
    return AccuracyItemResult(
        0.0,
        "incorrect",
        f"Numeric mismatch: got {got_num}, expected {exp_num} (diff {diff:g}, tolerance ±{allowed:g}).",
        {"method": "numeric", "expected": exp_num, "extracted": got_num, "diff": round(diff, 6), "tolerance": allowed},
    )


def _score_multiple_choice(response: str, expected: str, rubric: dict[str, Any]) -> AccuracyItemResult:
    exp_letter = extract_choice_letter(expected) or expected.strip().upper()[:1]
    if not exp_letter or exp_letter not in "ABCDE":
        return AccuracyItemResult(None, "unscored", "Expected multiple-choice option letter (A-E) missing.")
    got_letter = extract_choice_letter(response)
    if got_letter == exp_letter:
        return AccuracyItemResult(
            100.0,
            "correct",
            f"Selected correct option {exp_letter}.",
            {"method": "multiple_choice", "expected": exp_letter, "extracted": got_letter},
        )
    # Fallback: check expected option text if provided in rubric
    expected_text = str(rubric.get("expected_option_text") or "").strip()
    if expected_text and normalize_text(expected_text) in normalize_text(response) and not got_letter:
        return AccuracyItemResult(
            85.0,
            "partially_correct",
            f"Mentioned option text '{expected_text}' without explicit letter {exp_letter}.",
            {"method": "multiple_choice", "expected": exp_letter, "extracted": None, "text_matched": True},
        )
    return AccuracyItemResult(
        0.0,
        "incorrect",
        f"Selected {got_letter or 'no clear option'}, expected {exp_letter}.",
        {"method": "multiple_choice", "expected": exp_letter, "extracted": got_letter},
    )


def _score_rubric_keywords(response: str, expected: str, rubric: dict[str, Any]) -> AccuracyItemResult:
    """Transparent keyword/rubric scoring. Supports required, bonus, and forbidden terms."""
    text = (response or "").lower()
    norm = normalize_text(response)
    required = [str(k).strip().lower() for k in (rubric.get("required_keywords") or []) if str(k).strip()]
    any_groups = rubric.get("any_of_groups") or []  # list of lists of synonyms
    forbidden = [str(k).strip().lower() for k in (rubric.get("forbidden_keywords") or []) if str(k).strip()]
    min_words = int(rubric.get("min_words", 0) or 0)
    max_words = int(rubric.get("max_words", 0) or 0)

    if not required and not any_groups and not min_words and not max_words:
        # Derive simple expected tokens fallback if no rubric terms provided
        if not expected:
            return AccuracyItemResult(None, "unscored", "No rubric criteria or expected keywords defined.")
        required = [w for w in normalize_text(expected).split() if len(w) > 3][:8]
        if not required:
            return AccuracyItemResult(None, "unscored", "Unable to build keyword rubric from expected answer.")

    matched: list[str] = []
    missing: list[str] = []
    total_points = 0.0
    earned_points = 0.0

    for kw in required:
        total_points += 1.0
        if kw in text or normalize_text(kw) in norm:
            earned_points += 1.0
            matched.append(kw)
        else:
            missing.append(kw)

    for group in any_groups:
        opts = [str(o).strip().lower() for o in group if str(o).strip()]
        if not opts:
            continue
        total_points += 1.0
        hit = next((o for o in opts if o in text or normalize_text(o) in norm), None)
        if hit:
            earned_points += 1.0
            matched.append(hit)
        else:
            missing.append(f"one of ({'/'.join(opts)})")

    word_count = len((response or "").split())
    constraint_notes: list[str] = []
    if min_words > 0:
        total_points += 0.5
        if word_count >= min_words:
            earned_points += 0.5
        else:
            constraint_notes.append(f"below min_words ({word_count} < {min_words})")
    if max_words > 0:
        total_points += 0.5
        if word_count <= max_words:
            earned_points += 0.5
        else:
            constraint_notes.append(f"above max_words ({word_count} > {max_words})")

    forbidden_hits = [fk for fk in forbidden if fk in text]
    raw_score = (earned_points / total_points * 100.0) if total_points > 0 else 0.0
    penalty = 25.0 * len(forbidden_hits)
    final_score = round(max(0.0, min(100.0, raw_score - penalty)), 2)

    if final_score >= 85.0:
        status = "correct"
    elif final_score >= 40.0:
        status = "partially_correct"
    else:
        status = "incorrect"

    parts = [f"Matched {len(matched)} rubric item(s)"]
    if missing:
        parts.append(f"missing: {', '.join(missing[:5])}")
    if forbidden_hits:
        parts.append(f"forbidden term penalty: {', '.join(forbidden_hits)}")
    if constraint_notes:
        parts.append("; ".join(constraint_notes))

    return AccuracyItemResult(
        final_score,
        status,
        ". ".join(parts) + ".",
        {
            "method": "rubric",
            "matched": matched,
            "missing": missing,
            "forbidden_hits": forbidden_hits,
            "word_count": word_count,
            "earned_points": round(earned_points, 2),
            "total_points": round(total_points, 2),
        },
    )


def _extract_python_code(text: str) -> str:
    """Extract Python code block from markdown fences, or return raw text."""
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", text or "", re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return (text or "").strip()


_FORBIDDEN_IMPORTS = {
    "os", "sys", "subprocess", "shutil", "socket", "urllib", "http", "requests",
    "pathlib", "ctypes", "multiprocessing", "threading", "pickle", "marshal", "importlib",
}
_FORBIDDEN_CALLS = {"open", "eval", "exec", "compile", "__import__", "input"}


def _static_code_safety_check(code: str) -> tuple[bool, str]:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, f"Syntax error: {exc.msg} (line {exc.lineno})"
    for node in ast.walk(tree):
        name = getattr(node, "attr", None) if isinstance(node, ast.Attribute) else getattr(node, "id", None)
        if isinstance(name, str) and name.startswith("__"):
            return False, f"Blocked dunder access '{name}' in restricted mode."
        if isinstance(node, ast.Attribute) and node.attr in ("format", "format_map", "gi_frame", "f_back", "f_globals"):
            return False, f"Blocked attribute '{node.attr}' in restricted mode."
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in _FORBIDDEN_IMPORTS:
                    return False, f"Blocked import '{root}' in restricted mode."
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root in _FORBIDDEN_IMPORTS:
                return False, f"Blocked import '{root}' in restricted mode."
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in _FORBIDDEN_CALLS:
                return False, f"Blocked builtin call '{node.func.id}' in restricted mode."
    return True, "Static AST check passed."


def _score_code_safe(
    response: str,
    expected: str,
    rubric: dict[str, Any],
    allow_restricted_code_exec: bool = False,
) -> AccuracyItemResult:
    """Score code explanations via rubric, or optionally run user-approved unit assertions
    in a restricted subprocess (safe by default — never executes arbitrary code without opt-in).
    """
    test_assertions = rubric.get("unit_tests") or []
    func_name = rubric.get("function_name", "")

    if allow_restricted_code_exec and test_assertions and func_name:
        code = _extract_python_code(response)
        safe, msg = _static_code_safety_check(code)
        if not safe:
            return AccuracyItemResult(
                0.0,
                "incorrect",
                f"Code rejected before execution: {msg}",
                {"method": "code_safe", "executed": False, "ast_note": msg},
            )
        # Restricted execution harness with short timeout and empty environment
        harness = (
            "import json\n"
            "SAFE_BUILTINS = {'len': len, 'range': range, 'sum': sum, 'min': min, 'max': max, "
            "'abs': abs, 'int': int, 'float': float, 'str': str, 'list': list, 'dict': dict, "
            "'set': set, 'tuple': tuple, 'sorted': sorted, 'enumerate': enumerate, 'zip': zip, "
            "'bool': bool, 'round': round, 'any': any, 'all': all, 'reversed': reversed, "
            "'isinstance': isinstance, 'ValueError': ValueError, 'TypeError': TypeError}\n"
            "ns = {'__builtins__': SAFE_BUILTINS}\n"
            f"exec({code!r}, ns)\n"
            f"fn = ns.get({func_name!r})\n"
            "assert callable(fn), 'Function not defined'\n"
            f"tests = {test_assertions!r}\n"
            "passed = 0\n"
            "errors = []\n"
            "for i, t in enumerate(tests):\n"
            "    try:\n"
            "        res = fn(*t['args'])\n"
            "        if res == t['expected']:\n"
            "            passed += 1\n"
            "        else:\n"
            "            errors.append(f'test {i+1}: got {res!r}, expected {t[\"expected\"]!r}')\n"
            "    except Exception as e:\n"
            "        errors.append(f'test {i+1}: {e}')\n"
            "print(json.dumps({'passed': passed, 'total': len(tests), 'errors': errors}))\n"
        )
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-S", "-c", harness],
                capture_output=True,
                text=True,
                timeout=3.0,
                env={k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ},
            )
            if proc.returncode == 0:
                import json as _json
                out = _json.loads(proc.stdout.strip().splitlines()[-1])
                passed = int(out["passed"])
                total = int(out["total"])
                score = round((passed / total) * 100.0, 2) if total else 0.0
                status = "correct" if passed == total else ("partially_correct" if passed > 0 else "incorrect")
                return AccuracyItemResult(
                    score,
                    status,
                    f"Restricted test runner: {passed}/{total} assertion(s) passed.",
                    {"method": "code_safe", "executed": True, "passed": passed, "total": total, "errors": out.get("errors", [])},
                )
            return AccuracyItemResult(
                0.0,
                "incorrect",
                f"Restricted execution error: {(proc.stderr or 'failed')[:160]}",
                {"method": "code_safe", "executed": True},
            )
        except subprocess.TimeoutExpired:
            return AccuracyItemResult(
                0.0,
                "incorrect",
                "Restricted code execution timed out (>3s).",
                {"method": "code_safe", "executed": True, "timed_out": True},
            )

    # Default safe mode: static rubric scoring (no host code execution)
    base = _score_rubric_keywords(response, expected, rubric)
    base.details["method"] = "code_safe_rubric"
    base.details["executed"] = False
    if test_assertions and not allow_restricted_code_exec:
        base.explanation += " (Code execution disabled by default — scored via rubric.)"
    return base


def _score_classification(response: str, expected: str, rubric: dict[str, Any]) -> AccuracyItemResult:
    """Single-item label extraction for classification suites; suite-level P/R/F1 computed in aggregate."""
    labels = [str(l).strip().lower() for l in (rubric.get("labels") or []) if str(l).strip()]
    exp = (expected or "").strip().lower()
    resp_norm = normalize_text(response)
    predicted = None
    if labels:
        found = []
        for lbl in labels:
            m = re.search(rf"\b{re.escape(normalize_text(lbl))}\b", resp_norm)
            if m:
                found.append((m.start(), lbl))
        if found:
            predicted = min(found)[1]
    if predicted is None:
        predicted = resp_norm.split()[0] if resp_norm else ""
    ok = bool(exp and predicted == exp)
    return AccuracyItemResult(
        100.0 if ok else 0.0,
        "correct" if ok else "incorrect",
        f"Classification label: predicted '{predicted or 'none'}', expected '{exp}'.",
        {"method": "classification", "predicted_label": predicted, "expected_label": exp, "labels": labels},
    )


def score_accuracy_item(
    scoring_method: str,
    response: str,
    expected_answer: str,
    rubric: dict[str, Any] | None = None,
    allow_restricted_code_exec: bool = False,
) -> AccuracyItemResult:
    """Score a single accuracy test case using the configured documented method."""
    rubric = rubric or {}
    method = (scoring_method or "normalized_match").lower()
    if not (response or "").strip():
        return AccuracyItemResult(0.0, "incorrect", "Empty model response.", {"method": method, "empty": True})

    if method == "exact_match":
        return _score_exact_match(response, expected_answer)
    if method == "normalized_match":
        return _score_normalized_match(response, expected_answer, rubric)
    if method == "numeric":
        return _score_numeric(response, expected_answer, rubric)
    if method == "multiple_choice":
        return _score_multiple_choice(response, expected_answer, rubric)
    if method in ("rubric", "keyword"):
        return _score_rubric_keywords(response, expected_answer, rubric)
    if method == "code_safe":
        return _score_code_safe(response, expected_answer, rubric, allow_restricted_code_exec)
    if method == "classification":
        return _score_classification(response, expected_answer, rubric)

    return _score_normalized_match(response, expected_answer, rubric)


def compute_classification_metrics(pairs: list[tuple[str, str]]) -> dict[str, Any] | None:
    """Compute macro precision, recall, and F1 from (expected, predicted) label pairs."""
    if not pairs:
        return None
    labels = sorted({e for e, _ in pairs if e})
    if not labels:
        return None
    per_label: dict[str, dict[str, float]] = {}
    for lbl in labels:
        tp = sum(1 for e, p in pairs if e == lbl and p == lbl)
        fp = sum(1 for e, p in pairs if e != lbl and p == lbl)
        fn = sum(1 for e, p in pairs if e == lbl and p != lbl)
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        per_label[lbl] = {
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "support": sum(1 for e, _ in pairs if e == lbl),
        }
    macro_p = sum(v["precision"] for v in per_label.values()) / len(labels)
    macro_r = sum(v["recall"] for v in per_label.values()) / len(labels)
    macro_f1 = sum(v["f1"] for v in per_label.values()) / len(labels)
    return {
        "macro_precision": round(macro_p, 4),
        "macro_recall": round(macro_r, 4),
        "macro_f1": round(macro_f1, 4),
        "sample_count": len(pairs),
        "per_label": per_label,
        "confusion_summary": dict(Counter(f"{e}->{p}" for e, p in pairs)),
    }


def aggregate_accuracy(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate accuracy category results into a transparent 0-100 summary."""
    acc_items = [r for r in results if r.get("category") == "accuracy"]
    if not acc_items:
        return {
            "evaluated": False,
            "score": None,
            "reason": "No accuracy test cases evaluated.",
            "sample_count": 0,
        }

    scored = [r for r in acc_items if _effective_score(r) is not None]
    unscored = len(acc_items) - len(scored)
    correct = sum(1 for r in scored if _effective_status(r) == "correct")
    partial = sum(1 for r in scored if _effective_status(r) == "partially_correct")
    incorrect = sum(1 for r in scored if _effective_status(r) in ("incorrect", "error"))

    mean_score = round(sum(float(_effective_score(r)) for r in scored) / len(scored), 2) if scored else None
    exact_items = [r for r in scored if r.get("scoring_method") in ("exact_match", "normalized_match", "multiple_choice", "numeric")]
    exact_rate = (
        round(sum(1 for r in exact_items if _effective_status(r) == "correct") / len(exact_items) * 100.0, 2)
        if exact_items
        else None
    )

    # Classification P/R/F1 if labelled classification items exist
    clf_pairs = []
    for r in acc_items:
        if r.get("scoring_method") == "classification":
            det = r.get("details") or {}
            exp = str(det.get("expected_label") or "").strip().lower()
            pred = str(det.get("predicted_label") or "").strip().lower()
            if exp:
                clf_pairs.append((exp, pred))
    clf_metrics = compute_classification_metrics(clf_pairs) if clf_pairs else None

    # Breakdown by domain
    by_domain: dict[str, list[float]] = {}
    for r in scored:
        by_domain.setdefault(r.get("domain", "General"), []).append(float(_effective_score(r)))
    domain_scores = {d: round(sum(vs) / len(vs), 2) for d, vs in sorted(by_domain.items())}

    return {
        "evaluated": mean_score is not None,
        "score": mean_score,
        "sample_count": len(acc_items),
        "scored_count": len(scored),
        "unscored_count": unscored,
        "correct_count": correct,
        "partially_correct_count": partial,
        "incorrect_count": incorrect,
        "pass_rate": round((correct / len(scored)) * 100.0, 2) if scored else None,
        "exact_match_rate": exact_rate,
        "classification_metrics": clf_metrics,
        "by_domain": domain_scores,
        "metric_definition": "Mean of individual 0–100 item scores across scored accuracy tasks (excluding unscored items).",
    }


def _effective_score(r: dict[str, Any]) -> float | None:
    if r.get("human_review_status") in ("approved", "overridden") and r.get("human_review_score") is not None:
        return float(r["human_review_score"])
    return r.get("score")


def _effective_status(r: dict[str, Any]) -> str:
    hrs = r.get("human_review_status")
    if hrs == "overridden" and r.get("human_review_score") is not None:
        s = float(r["human_review_score"])
        return "correct" if s >= 85 else ("partially_correct" if s >= 40 else "incorrect")
    return str(r.get("status") or "unscored")
