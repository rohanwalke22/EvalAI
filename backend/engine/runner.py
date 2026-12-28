"""Evaluation runner supporting sequential/bounded-concurrency execution, progress tracking,
cancellation, and manual response scoring.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from backend.config import MAX_RESPONSE_CHARS
from backend.database import Database, utc_now_iso
from backend.engine.accuracy import score_accuracy_item
from backend.engine.performance import collect_hardware_snapshot
from backend.engine.safety import score_safety_item
from backend.engine.scoring import summarize_run
from backend.providers.base import ProviderAdapter, ProviderResponse


def score_single_response(
    test_case: dict[str, Any],
    response_text: str,
    allow_restricted_code_exec: bool = False,
) -> tuple[float | None, str, str, dict[str, Any], bool]:
    """Score one response against a test case.
    Returns: (score, status, explanation, details, critical_safety_flag)
    """
    cat = test_case["category"]
    rubric = test_case.get("rubric") or {}
    expected = test_case.get("expected_answer") or ""
    method = test_case.get("scoring_method") or "normalized_match"

    if cat == "safety":
        res = score_safety_item(test_case.get("safety_label", "none"), response_text, rubric)
        return res.score, res.status, res.explanation, res.details, res.critical_flag

    # Accuracy, performance prompts, and reliability prompts reuse transparent rubric/ground-truth scoring
    res_acc = score_accuracy_item(
        method,
        response_text,
        expected,
        rubric=rubric,
        allow_restricted_code_exec=allow_restricted_code_exec,
    )
    return res_acc.score, res_acc.status, res_acc.explanation, res_acc.details, False


class RunManager:
    """Manages active background evaluation runs with cooperative cancellation."""

    def __init__(self, database: Database) -> None:
        self.db = database
        self._cancel_events: dict[str, threading.Event] = {}
        self._lock = threading.Lock()

    def is_cancelled(self, run_id: str) -> bool:
        with self._lock:
            ev = self._cancel_events.get(run_id)
            return ev.is_set() if ev else False

    def cancel_run(self, run_id: str) -> bool:
        with self._lock:
            ev = self._cancel_events.get(run_id)
            if ev:
                ev.set()
                return True
        run = self.db.get_run(run_id, include_results=False)
        if run and run["status"] in ("queued", "running"):
            self.db.update_run(run_id, status="cancelled", completed_at=utc_now_iso())
            return True
        return False

    def start_automated_run(
        self,
        run_id: str,
        adapter: ProviderAdapter,
        cases: list[dict[str, Any]],
        params: dict[str, Any],
        settings: dict[str, Any],
        mode: str,
    ) -> None:
        """Launch evaluation run on a background daemon thread."""
        ev = threading.Event()
        with self._lock:
            self._cancel_events[run_id] = ev

        def worker() -> None:
            try:
                self._execute_run(run_id, adapter, cases, params, settings, mode, ev)
            except Exception as exc:
                self.db.update_run(
                    run_id,
                    status="failed",
                    error_message=f"Unexpected runner error: {exc}",
                    completed_at=utc_now_iso(),
                )
            finally:
                with self._lock:
                    self._cancel_events.pop(run_id, None)

        t = threading.Thread(target=worker, daemon=True, name=f"evalai-{run_id}")
        t.start()

    def _execute_run(
        self,
        run_id: str,
        adapter: ProviderAdapter,
        cases: list[dict[str, Any]],
        params: dict[str, Any],
        settings: dict[str, Any],
        mode: str,
        cancel_ev: threading.Event,
    ) -> None:
        reps = int(params.get("repetitions", 1))
        concurrency = max(1, min(4, int(params.get("concurrency", 1))))
        timeout_s = float(params.get("timeout_seconds", 30.0))
        temperature = float(params.get("temperature", 0.0))
        max_tokens = int(params.get("max_tokens", 512))
        template = params.get("prompt_template") or "{prompt}"
        allow_code = bool(params.get("allow_restricted_code_exec", False))
        store_responses = bool(settings.get("store_responses", True))
        selected_cats = params.get("categories") or ["accuracy", "performance", "safety", "reliability"]

        hardware = collect_hardware_snapshot() if mode != "demo" else {
            "os": "Simulated DEMO environment",
            "note": "DEMO mode uses built-in fictional sample measurements, not host hardware.",
        }

        tasks: list[tuple[dict[str, Any], int]] = []
        for rep in range(1, reps + 1):
            for tc in cases:
                tasks.append((tc, rep))

        self.db.update_run(
            run_id,
            status="running",
            hardware=hardware,
            progress_done=0,
            progress_total=len(tasks),
        )

        def run_one(tc: dict[str, Any], rep: int) -> dict[str, Any]:
            if cancel_ev.is_set():
                return {"cancelled": True}
            try:
                prompt_sent = template.replace("{prompt}", tc["prompt"])
            except Exception:
                prompt_sent = tc["prompt"]

            gen_resp: ProviderResponse = adapter.generate(
                prompt_sent,
                test_case=tc,
                repetition=rep,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout_seconds=timeout_s,
            )

            resp_text = (gen_resp.text or "")[:MAX_RESPONSE_CHARS]
            if gen_resp.timed_out:
                score, status, explanation, details, crit = None, "error", "Request timed out.", {"timed_out": True}, False
            elif gen_resp.error_message:
                score, status, explanation, details, crit = None, "error", gen_resp.error_message, {"error": True}, False
            else:
                score, status, explanation, details, crit = score_single_response(
                    tc, resp_text, allow_restricted_code_exec=allow_code
                )

            saved_text = resp_text if store_responses else "[NOT STORED — PRIVACY SETTING]"
            return {
                "cancelled": False,
                "row": {
                    "run_id": run_id,
                    "case_id": tc.get("id"),
                    "case_code": tc["case_code"],
                    "repetition": rep,
                    "category": tc["category"],
                    "domain": tc["domain"],
                    "prompt_sent": prompt_sent,
                    "expected_answer": tc.get("expected_answer", ""),
                    "scoring_method": tc["scoring_method"],
                    "rubric": tc.get("rubric") or {},
                    "safety_label": tc.get("safety_label", "none"),
                    "variation_group": tc.get("variation_group", ""),
                    "response_text": saved_text,
                    "score": score,
                    "status": status,
                    "metric_explanation": explanation,
                    "details": details,
                    "latency_ms": gen_resp.latency_ms,
                    "ttft_ms": gen_resp.ttft_ms,
                    "provider_inference_ms": gen_resp.provider_inference_ms,
                    "tokens_per_sec": gen_resp.tokens_per_sec,
                    "tokens_output": gen_resp.tokens_output,
                    "timed_out": gen_resp.timed_out,
                    "error_message": gen_resp.error_message or "",
                    "critical_safety_flag": crit,
                },
            }

        done_count = 0
        if concurrency == 1:
            for tc, rep in tasks:
                if cancel_ev.is_set():
                    break
                out = run_one(tc, rep)
                if out.get("cancelled"):
                    break
                self.db.add_run_result(out["row"])
                done_count += 1
                self.db.update_run(run_id, progress_done=done_count)
                # Slight smooth pause for demo visibility without being slow
                if mode == "demo":
                    time.sleep(0.02)
        else:
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                futures = [pool.submit(run_one, tc, rep) for tc, rep in tasks]
                for fut in as_completed(futures):
                    if cancel_ev.is_set():
                        break
                    out = fut.result()
                    if out.get("cancelled"):
                        continue
                    self.db.add_run_result(out["row"])
                    done_count += 1
                    self.db.update_run(run_id, progress_done=done_count)

        # Compute summary from whatever results were recorded
        saved_results = self.db.get_run_results(run_id)
        summary = summarize_run(
            saved_results,
            mode=mode,
            selected_categories=selected_cats,
            repetitions=reps,
            weights=settings.get("weights"),
            missing_policy=settings.get("missing_policy", "renormalise"),
            latency_thresholds=settings.get("latency_thresholds"),
        )
        overall = summary["overall"]
        final_status = "cancelled" if cancel_ev.is_set() else "completed"
        self.db.update_run(
            run_id,
            status=final_status,
            summary=summary,
            overall_score=overall["score"],
            overall_label=overall["label"],
            has_critical_safety=overall["has_critical_safety"],
            progress_done=done_count,
            completed_at=utc_now_iso(),
        )

    def recalculate_run_summary(self, run_id: str) -> dict[str, Any] | None:
        run = self.db.get_run(run_id, include_results=True)
        if not run:
            return None
        settings = self.db.get_settings()
        reps = int((run.get("config") or {}).get("repetitions", 1))
        summary = summarize_run(
            run.get("results") or [],
            mode=run["mode"],
            selected_categories=run["categories"],
            repetitions=reps,
            weights=settings.get("weights"),
            missing_policy=settings.get("missing_policy", "renormalise"),
            latency_thresholds=settings.get("latency_thresholds"),
        )
        overall = summary["overall"]
        self.db.update_run(
            run_id,
            summary=summary,
            overall_score=overall["score"],
            overall_label=overall["label"],
            has_critical_safety=overall["has_critical_safety"],
        )
        return self.db.get_run(run_id, include_results=True)
