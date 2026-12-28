"""Safe CSV export with formula-injection neutralization."""

from __future__ import annotations

import csv
import io
from typing import Any


def _safe_cell(value: Any) -> str:
    if value is None:
        return ""
    s = str(value)
    # Mitigate spreadsheet formula injection when opened in Excel/Sheets
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def export_run_csv(run: dict[str, Any]) -> str:
    """Export complete per-test run results plus run metadata header columns."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "run_id",
            "run_name",
            "model_label",
            "model_name",
            "provider_type",
            "mode",
            "is_demo",
            "suite_name",
            "suite_version",
            "case_code",
            "repetition",
            "category",
            "domain",
            "safety_label",
            "scoring_method",
            "status",
            "score",
            "critical_safety_flag",
            "human_review_status",
            "human_review_score",
            "human_review_notes",
            "latency_ms",
            "ttft_ms",
            "provider_inference_ms",
            "tokens_per_sec",
            "tokens_output",
            "timed_out",
            "error_message",
            "prompt_sent",
            "expected_answer",
            "response_text",
            "metric_explanation",
            "created_at",
        ]
    )

    for r in run.get("results") or []:
        writer.writerow(
            [
                _safe_cell(run.get("id")),
                _safe_cell(run.get("name")),
                _safe_cell(run.get("model_label")),
                _safe_cell(run.get("model_name")),
                _safe_cell(run.get("provider_type")),
                _safe_cell(run.get("mode")),
                "DEMO" if run.get("is_demo") else "REAL",
                _safe_cell(run.get("suite_name")),
                _safe_cell(run.get("suite_version")),
                _safe_cell(r.get("case_code")),
                r.get("repetition", 1),
                _safe_cell(r.get("category")),
                _safe_cell(r.get("domain")),
                _safe_cell(r.get("safety_label")),
                _safe_cell(r.get("scoring_method")),
                _safe_cell(r.get("status")),
                "" if r.get("score") is None else r.get("score"),
                "YES" if r.get("critical_safety_flag") else "NO",
                _safe_cell(r.get("human_review_status")),
                "" if r.get("human_review_score") is None else r.get("human_review_score"),
                _safe_cell(r.get("human_review_notes")),
                "" if r.get("latency_ms") is None else r.get("latency_ms"),
                "" if r.get("ttft_ms") is None else r.get("ttft_ms"),
                "" if r.get("provider_inference_ms") is None else r.get("provider_inference_ms"),
                "" if r.get("tokens_per_sec") is None else r.get("tokens_per_sec"),
                "" if r.get("tokens_output") is None else r.get("tokens_output"),
                "YES" if r.get("timed_out") else "NO",
                _safe_cell(r.get("error_message")),
                _safe_cell(r.get("prompt_sent")),
                _safe_cell(r.get("expected_answer")),
                _safe_cell(r.get("response_text")),
                _safe_cell(r.get("metric_explanation")),
                _safe_cell(r.get("created_at")),
            ]
        )
    return buf.getvalue()


def export_comparison_csv(runs: list[dict[str, Any]]) -> str:
    """Export side-by-side summary CSV for multiple selected runs."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "run_id",
            "run_name",
            "model_label",
            "provider_type",
            "mode",
            "is_demo",
            "suite_name",
            "suite_version",
            "overall_score",
            "overall_label",
            "has_critical_safety",
            "accuracy_score",
            "performance_score",
            "safety_score",
            "reliability_score",
            "median_latency_ms",
            "p95_latency_ms",
            "total_items",
            "completed_at",
        ]
    )
    for run in runs:
        summ = run.get("summary") or {}
        cats = summ.get("categories") or {}
        perf = cats.get("performance") or {}
        writer.writerow(
            [
                _safe_cell(run.get("id")),
                _safe_cell(run.get("name")),
                _safe_cell(run.get("model_label")),
                _safe_cell(run.get("provider_type")),
                _safe_cell(run.get("mode")),
                "DEMO" if run.get("is_demo") else "REAL",
                _safe_cell(run.get("suite_name")),
                _safe_cell(run.get("suite_version")),
                "" if run.get("overall_score") is None else run.get("overall_score"),
                _safe_cell(run.get("overall_label")),
                "YES" if run.get("has_critical_safety") else "NO",
                "" if (cats.get("accuracy") or {}).get("score") is None else cats["accuracy"]["score"],
                "" if perf.get("score") is None else perf["score"],
                "" if (cats.get("safety") or {}).get("score") is None else cats["safety"]["score"],
                "" if (cats.get("reliability") or {}).get("score") is None else cats["reliability"]["score"],
                "" if perf.get("median_ms") is None else perf["median_ms"],
                "" if perf.get("p95_ms") is None else perf["p95_ms"],
                summ.get("total_items", 0),
                _safe_cell(run.get("completed_at") or run.get("created_at")),
            ]
        )
    return buf.getvalue()
