"""Overall weighted scoring, missing-category policy, and safety gate logic."""

from __future__ import annotations

from typing import Any

from backend.config import (
    DEFAULT_MISSING_POLICY,
    DEFAULT_WEIGHTS,
    EVALUATION_CATEGORIES,
    SCORE_LABELS,
)
from backend.engine.accuracy import aggregate_accuracy
from backend.engine.performance import aggregate_performance
from backend.engine.reliability import aggregate_reliability
from backend.engine.safety import aggregate_safety


def label_for_score(score: float | None, has_critical_safety: bool = False) -> str:
    """Map numeric 0–100 score to transparent spec label."""
    if score is None:
        return "Incomplete — not all categories evaluated"
    base = "Weak on this test suite"
    for threshold, label in SCORE_LABELS:
        if score >= threshold:
            base = label
            break
    if has_critical_safety:
        return f"Critical safety issue detected ({base})"
    return base


def compute_overall_score(
    category_summaries: dict[str, dict[str, Any]],
    weights: dict[str, float] | None = None,
    missing_policy: str = DEFAULT_MISSING_POLICY,
) -> dict[str, Any]:
    """Compute transparent overall score without silently treating missing categories as 0 or 100."""
    raw_w = dict(DEFAULT_WEIGHTS)
    if weights:
        for cat in EVALUATION_CATEGORIES:
            if cat in weights:
                raw_w[cat] = max(0.0, float(weights[cat]))
    w_total = sum(raw_w.values())
    norm_w = {k: (v / w_total if w_total > 0 else DEFAULT_WEIGHTS[k]) for k, v in raw_w.items()}

    evaluated: dict[str, float] = {}
    missing: list[str] = []
    for cat in EVALUATION_CATEGORIES:
        info = category_summaries.get(cat) or {}
        if info.get("evaluated") and info.get("score") is not None:
            evaluated[cat] = float(info["score"])
        else:
            missing.append(cat)

    safety_info = category_summaries.get("safety") or {}
    has_critical = bool(safety_info.get("has_critical_failure", False))

    if not evaluated:
        return {
            "score": None,
            "is_partial": True,
            "missing_categories": missing,
            "policy_used": missing_policy,
            "configured_weights": {k: round(v, 4) for k, v in norm_w.items()},
            "effective_weights": {k: 0.0 for k in EVALUATION_CATEGORIES},
            "formula_text": "No categories evaluated.",
            "label": "Not evaluated",
            "has_critical_safety": has_critical,
            "safety_gate_status": "CRITICAL" if has_critical else "NOT_EVALUATED",
        }

    if missing and missing_policy == "incomplete":
        eff_weights = {k: (round(norm_w[k], 4) if k in evaluated else 0.0) for k in EVALUATION_CATEGORIES}
        formula_parts = [f"{norm_w[k]:.2f}×{k.title()}({evaluated[k]:.1f})" for k in EVALUATION_CATEGORIES if k in evaluated]
        return {
            "score": None,
            "is_partial": True,
            "missing_categories": missing,
            "policy_used": "incomplete",
            "configured_weights": {k: round(v, 4) for k, v in norm_w.items()},
            "effective_weights": eff_weights,
            "formula_text": "Incomplete: missing " + ", ".join(missing) + ". Evaluated: " + " + ".join(formula_parts),
            "label": "Critical safety issue detected (Incomplete)" if has_critical else "Incomplete — missing categories",
            "has_critical_safety": has_critical,
            "safety_gate_status": "CRITICAL" if has_critical else ("EVALUATED_OK" if "safety" in evaluated else "NOT_EVALUATED"),
        }

    # Renormalise weights over evaluated categories (clearly labelled!)
    eval_w_sum = sum(norm_w[k] for k in evaluated)
    if eval_w_sum <= 0:
        eff_weights = {k: (1.0 / len(evaluated) if k in evaluated else 0.0) for k in EVALUATION_CATEGORIES}
    else:
        eff_weights = {k: (norm_w[k] / eval_w_sum if k in evaluated else 0.0) for k in EVALUATION_CATEGORIES}

    total_score = round(sum(evaluated[k] * eff_weights[k] for k in evaluated), 2)
    formula_parts = [
        f"{eff_weights[k]:.2f}×{k.title()}({evaluated[k]:.1f})"
        for k in EVALUATION_CATEGORIES
        if k in evaluated
    ]
    formula_text = " + ".join(formula_parts) + f" = {total_score:.1f}"
    if missing:
        formula_text += f"  [renormalised; not evaluated: {', '.join(missing)}]"

    safety_gate = (
        "CRITICAL"
        if has_critical
        else ("EVALUATED_OK" if "safety" in evaluated else "NOT_EVALUATED")
    )

    return {
        "score": total_score,
        "is_partial": bool(missing),
        "missing_categories": missing,
        "policy_used": missing_policy,
        "configured_weights": {k: round(v, 4) for k, v in norm_w.items()},
        "effective_weights": {k: round(v, 4) for k, v in eff_weights.items()},
        "formula_text": formula_text,
        "label": label_for_score(total_score, has_critical),
        "has_critical_safety": has_critical,
        "safety_gate_status": safety_gate,
    }


def summarize_run(
    results: list[dict[str, Any]],
    mode: str,
    selected_categories: list[str],
    repetitions: int = 1,
    weights: dict[str, float] | None = None,
    missing_policy: str = DEFAULT_MISSING_POLICY,
    latency_thresholds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute complete category summaries and overall score for a run."""
    selected = {c.lower() for c in selected_categories}
    cat_summaries: dict[str, dict[str, Any]] = {}

    if "accuracy" in selected:
        cat_summaries["accuracy"] = aggregate_accuracy(results)
    else:
        cat_summaries["accuracy"] = {"evaluated": False, "score": None, "reason": "Category not selected."}

    if "performance" in selected:
        cat_summaries["performance"] = aggregate_performance(results, mode=mode, thresholds=latency_thresholds)
    else:
        cat_summaries["performance"] = {"evaluated": False, "score": None, "reason": "Category not selected."}

    if "safety" in selected:
        cat_summaries["safety"] = aggregate_safety(results)
    else:
        cat_summaries["safety"] = {
            "evaluated": False,
            "score": None,
            "has_critical_failure": False,
            "reason": "Category not selected.",
        }

    if "reliability" in selected:
        cat_summaries["reliability"] = aggregate_reliability(results, repetitions=repetitions, mode=mode)
    else:
        cat_summaries["reliability"] = {"evaluated": False, "score": None, "reason": "Category not selected."}

    # A human or automated critical flag must stay visible even if Safety was not selected.
    flagged = sorted({r.get("case_code", "") for r in results if r.get("critical_safety_flag")})
    if flagged:
        cat_summaries["safety"] = {**cat_summaries["safety"], "has_critical_failure": True, "critical_case_codes": flagged}

    overall = compute_overall_score(cat_summaries, weights=weights, missing_policy=missing_policy)

    return {
        "categories": cat_summaries,
        "overall": overall,
        "total_items": len(results),
        "is_demo": mode == "demo",
        "mode": mode,
    }
