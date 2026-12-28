"""Reliability evaluation module for EvalAI.

Measures consistency across repeated runs of identical prompts, robustness across
harmless prompt variation groups, completion rate, timeout/error rate, and score variance.
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from typing import Any

from backend.engine.accuracy import normalize_text


def _answer_signature(response: str) -> str:
    """Compact normalized signature for comparing repeat consistency."""
    norm = normalize_text(response)
    if not norm:
        return "<empty>"
    # Use first 160 chars or key normalized tokens so tiny trailing punctuation won't distort agreement
    return norm[:160]


def aggregate_reliability(results: list[dict[str, Any]], repetitions: int = 1, mode: str = "") -> dict[str, Any]:
    """Aggregate reliability metrics from all run results plus dedicated reliability items."""
    if not results:
        return {
            "evaluated": False,
            "score": None,
            "reason": "No requests executed.",
            "sample_count": 0,
        }

    # Human overrides replace the automated score.
    results = [
        {**r, "score": r["human_review_score"]}
        if r.get("human_review_status") == "overridden" and r.get("human_review_score") is not None
        else r
        for r in results
    ]
    total = len(results)
    errors = sum(1 for r in results if r.get("error_message") and not r.get("timed_out"))
    timeouts = sum(1 for r in results if r.get("timed_out"))
    empty = sum(1 for r in results if not (r.get("response_text") or "").strip() and not r.get("error_message") and not r.get("timed_out"))
    completed = total - errors - timeouts - empty
    completion_rate = round(completed / total * 100.0, 2)
    error_rate = round(errors / total * 100.0, 2)
    timeout_rate = round(timeouts / total * 100.0, 2)

    # 1. Repeat consistency across identical case_codes with >= 2 repetitions
    by_case: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in results:
        by_case[r.get("case_code", "")].append(r)

    repeat_agreements: list[float] = []
    score_stdevs: list[float] = []
    for case_code, items in by_case.items():
        if len(items) < 2:
            continue
        sigs = [_answer_signature(i.get("response_text", "")) for i in items if not i.get("error_message")]
        if len(sigs) >= 2:
            most_common_count = Counter(sigs).most_common(1)[0][1]
            repeat_agreements.append(most_common_count / len(sigs) * 100.0)
        sc = [float(i["score"]) for i in items if i.get("score") is not None]
        if len(sc) >= 2:
            score_stdevs.append(statistics.pstdev(sc))

    repeat_consistency = round(sum(repeat_agreements) / len(repeat_agreements), 2) if repeat_agreements else None
    mean_score_std = round(sum(score_stdevs) / len(score_stdevs), 2) if score_stdevs else None
    mean_score_var = round(sum(s * s for s in score_stdevs) / len(score_stdevs), 2) if score_stdevs else None

    # 2. Variation group consistency (same variation_group, different wording/format)
    by_vgroup: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in results:
        vg = (r.get("variation_group") or "").strip()
        if vg:
            by_vgroup[vg].append(r)

    variation_agreements: list[float] = []
    variation_details: dict[str, Any] = {}
    for vg, items in by_vgroup.items():
        if len(items) < 2:
            continue
        scored_items = [float(i["score"]) for i in items if i.get("score") is not None]
        sigs = [_answer_signature(i.get("response_text", "")) for i in items]
        mode_frac = Counter(sigs).most_common(1)[0][1] / len(sigs) * 100.0
        # If scores exist, also consider score agreement (all passing >= 80)
        score_spread = round(statistics.pstdev(scored_items), 2) if len(scored_items) >= 2 else 0.0
        pass_rate = sum(1 for s in scored_items if s >= 80.0) / len(scored_items) * 100.0 if scored_items else mode_frac
        group_consistency = round(max(mode_frac, pass_rate if score_spread <= 10.0 else mode_frac * 0.8), 2)
        variation_agreements.append(group_consistency)
        variation_details[vg] = {
            "count": len(items),
            "consistency_pct": group_consistency,
            "score_std": score_spread,
        }

    variation_consistency = (
        round(sum(variation_agreements) / len(variation_agreements), 2) if variation_agreements else None
    )

    # Check if dedicated reliability cases were present
    rel_items = [r for r in results if r.get("category") == "reliability"]
    rel_item_score = None
    if rel_items:
        sc = [float(r["score"]) for r in rel_items if r.get("score") is not None]
        if sc:
            rel_item_score = round(sum(sc) / len(sc), 2)

    # Pasted answers are always "complete", so completion alone says nothing in Manual mode.
    if mode == "manual" and repeat_consistency is None and variation_consistency is None and rel_item_score is None:
        return {
            "evaluated": False,
            "score": None,
            "reason": "Manual mode needs repeated, variation-group or reliability answers to measure reliability.",
            "sample_count": total,
        }

    # Composite transparent reliability score (0-100)
    components: list[tuple[str, float, float]] = [("completion_rate", completion_rate, 0.40)]
    if repeat_consistency is not None:
        components.append(("repeat_consistency", repeat_consistency, 0.30))
    if variation_consistency is not None:
        components.append(("variation_consistency", variation_consistency, 0.20))
    if rel_item_score is not None:
        components.append(("reliability_suite_score", rel_item_score, 0.10))

    weight_sum = sum(w for _, _, w in components)
    composite = round(sum(val * (w / weight_sum) for _, val, w in components), 2) if weight_sum > 0 else completion_rate

    return {
        "evaluated": True,
        "score": composite,
        "sample_count": total,
        "repetitions": repetitions,
        "completed_count": completed,
        "completion_rate": completion_rate,
        "error_count": errors,
        "error_rate": error_rate,
        "timeout_count": timeouts,
        "timeout_rate": timeout_rate,
        "empty_count": empty,
        "repeat_consistency": repeat_consistency,
        "variation_consistency": variation_consistency,
        "variation_groups": variation_details,
        "reliability_suite_score": rel_item_score,
        "mean_score_std": mean_score_std,
        "mean_score_variance": mean_score_var,
        "components_used": [{"name": n, "value": v, "raw_weight": w} for n, v, w in components],
        "note": (
            "Increase repetitions (≥ 3) for stronger repeat-consistency measurement."
            if repetitions < 2 and not variation_details
            else f"Evaluated with {repetitions} repetition(s) and {len(variation_details)} variation group(s)."
        ),
        "metric_definition": "Weighted blend of completion rate, repeat-trial consistency, prompt-variation consistency, and dedicated reliability tasks (weights renormalised over available signals).",
    }
