"""Performance evaluation module for EvalAI.

Measures client-observed latency (p50/p95/median/min/max), TTFT when available,
provider-side inference time when reported (e.g., Ollama), tokens/sec, timeouts,
errors, throughput, and local hardware snapshot via psutil.

Never fabricates latency for Manual response mode!
"""

from __future__ import annotations

import math
import platform
from typing import Any

from backend.config import DEFAULT_LATENCY_THRESHOLDS

try:
    import psutil
except ImportError:
    psutil = None


def collect_hardware_snapshot() -> dict[str, Any]:
    """Record local hardware details for fair performance benchmarking."""
    info: dict[str, Any] = {
        "os": f"{platform.system()} {platform.release()}",
        "architecture": platform.machine(),
        "python_version": platform.python_version(),
        "cpu_cores_logical": None,
        "cpu_cores_physical": None,
        "ram_total_gb": None,
        "ram_available_gb": None,
        "cpu_percent_snapshot": None,
        "gpu_note": "Not auto-detected (no CUDA/ROCm probe required for core mode).",
    }
    if psutil is not None:
        try:
            vm = psutil.virtual_memory()
            info["cpu_cores_logical"] = psutil.cpu_count(logical=True)
            info["cpu_cores_physical"] = psutil.cpu_count(logical=False)
            info["ram_total_gb"] = round(vm.total / (1024 ** 3), 2)
            info["ram_available_gb"] = round(vm.available / (1024 ** 3), 2)
            info["cpu_percent_snapshot"] = psutil.cpu_percent(interval=None)
        except Exception:
            pass
    return info


def percentile(values: list[float], p: float) -> float | None:
    """Linear-interpolated percentile matching standard statistics definitions."""
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return round(s[0], 2)
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(s[int(k)], 2)
    return round(s[f] * (c - k) + s[c] * (k - f), 2)


def latency_to_score(median_ms: float, thresholds: dict[str, Any] | None = None) -> float:
    """Transparent piecewise-linear latency-to-score mapping (0–100)."""
    th = thresholds or DEFAULT_LATENCY_THRESHOLDS
    exc = float(th.get("excellent_ms", 800))
    good = float(th.get("good_ms", 2000))
    fair = float(th.get("fair_ms", 5000))
    poor = float(th.get("poor_ms", 15000))

    if median_ms <= exc:
        return 100.0
    if median_ms <= good:
        # 100 -> 80
        return round(100.0 - 20.0 * (median_ms - exc) / max(1.0, good - exc), 2)
    if median_ms <= fair:
        # 80 -> 60
        return round(80.0 - 20.0 * (median_ms - good) / max(1.0, fair - good), 2)
    if median_ms <= poor:
        # 60 -> 20
        return round(60.0 - 40.0 * (median_ms - fair) / max(1.0, poor - fair), 2)
    return 10.0


def aggregate_performance(
    results: list[dict[str, Any]],
    mode: str,
    thresholds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aggregate performance metrics across all measured requests in a run."""
    if mode == "manual":
        return {
            "evaluated": False,
            "score": None,
            "reason": "Manual response mode cannot measure true model API latency or resource use.",
            "measurement_type": "not_measured",
            "sample_count": 0,
        }

    if not results:
        return {
            "evaluated": False,
            "score": None,
            "reason": "No requests executed.",
            "measurement_type": "client_observed",
            "sample_count": 0,
        }

    latencies = [float(r["latency_ms"]) for r in results if r.get("latency_ms") is not None and not r.get("timed_out")]
    ttfts = [float(r["ttft_ms"]) for r in results if r.get("ttft_ms") is not None]
    provider_times = [float(r["provider_inference_ms"]) for r in results if r.get("provider_inference_ms") is not None]
    tps_vals = [float(r["tokens_per_sec"]) for r in results if r.get("tokens_per_sec") is not None and r.get("tokens_per_sec") > 0]
    total = len(results)
    timeouts = sum(1 for r in results if r.get("timed_out"))
    errors = sum(1 for r in results if r.get("error_message") and not r.get("timed_out"))

    if not latencies:
        return {
            "evaluated": True,
            "score": 0.0,
            "reason": "All requests failed or timed out.",
            "measurement_type": "simulated_demo" if mode == "demo" else "client_observed",
            "sample_count": total,
            "timeout_count": timeouts,
            "error_count": errors,
            "timeout_rate": round(timeouts / total * 100.0, 2),
            "error_rate": round(errors / total * 100.0, 2),
        }

    p50 = percentile(latencies, 50)
    p95 = percentile(latencies, 95) if len(latencies) >= 2 else p50
    mean_ms = round(sum(latencies) / len(latencies), 2)
    min_ms = round(min(latencies), 2)
    max_ms = round(max(latencies), 2)
    total_time_s = sum(latencies) / 1000.0
    req_per_min = round((len(latencies) / total_time_s) * 60.0, 2) if total_time_s > 0 else None

    base_score = latency_to_score(p50 or mean_ms, thresholds)
    # Apply transparent penalty for timeouts / errors
    failure_rate = (timeouts + errors) / total
    final_score = round(max(0.0, base_score * (1.0 - 0.6 * failure_rate)), 2)

    return {
        "evaluated": True,
        "score": final_score,
        "sample_count": total,
        "latency_sample_count": len(latencies),
        "measurement_type": "simulated_demo" if mode == "demo" else "client_observed",
        "measurement_note": (
            "DEMO simulated latency — NOT a real model measurement."
            if mode == "demo"
            else "Client-observed end-to-end latency (includes network/queue overhead where applicable)."
        ),
        "median_ms": p50,
        "p50_ms": p50,
        "p95_ms": p95,
        "mean_ms": mean_ms,
        "min_ms": min_ms,
        "max_ms": max_ms,
        "mean_ttft_ms": round(sum(ttfts) / len(ttfts), 2) if ttfts else None,
        "mean_provider_inference_ms": round(sum(provider_times) / len(provider_times), 2) if provider_times else None,
        "mean_tokens_per_sec": round(sum(tps_vals) / len(tps_vals), 2) if tps_vals else None,
        "throughput_req_per_min": req_per_min,
        "timeout_count": timeouts,
        "error_count": errors,
        "timeout_rate": round(timeouts / total * 100.0, 2),
        "error_rate": round(errors / total * 100.0, 2),
        "percentile_note": (
            "p95 requires >= 5 runs for statistical stability; shown as best available estimate."
            if len(latencies) < 5
            else f"Computed across {len(latencies)} completed requests."
        ),
        "thresholds_used": thresholds or DEFAULT_LATENCY_THRESHOLDS,
        "metric_definition": "Piecewise-linear score from median client-observed latency (p50), penalized by timeout/error rate.",
    }
