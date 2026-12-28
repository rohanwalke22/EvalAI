"""Optional local Ollama adapter (connects to user's local Ollama server when running)."""

from __future__ import annotations

import os
import time
from typing import Any

import httpx

from backend.providers.base import ConnectionCheckResult, ProviderAdapter, ProviderResponse


class OllamaAdapter(ProviderAdapter):
    provider_type = "ollama"

    def __init__(self, model_name: str, base_url: str = "", api_key: str | None = None) -> None:
        default_url = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
        super().__init__(model_name=model_name, base_url=base_url or default_url, api_key=None)

    def check_connection(self, timeout_seconds: float = 5.0) -> ConnectionCheckResult:
        url = f"{self.base_url}/api/tags"
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                r = client.get(url)
                r.raise_for_status()
                data = r.json()
                models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
                if not models:
                    return ConnectionCheckResult(
                        ok=True,
                        status="connected",
                        message=f"Ollama is running at {self.base_url}, but no models are pulled yet.",
                        models=[],
                        guidance="Run `ollama pull llama3.2:1b` (or another small model suited to your RAM) in your terminal.",
                    )
                return ConnectionCheckResult(
                    ok=True,
                    status="connected",
                    message=f"Connected to local Ollama ({len(models)} model(s) found).",
                    models=models,
                )
        except Exception as exc:
            return ConnectionCheckResult(
                ok=False,
                status="offline",
                message=f"Ollama is not reachable at {self.base_url} ({type(exc).__name__}).",
                models=[],
                guidance=(
                    "Ollama is optional. To use local models: install Ollama from https://ollama.com, "
                    "start the service, and pull a lightweight model (e.g., `ollama pull qwen2.5:1.5b`). "
                    "Or use DEMO / Manual mode with zero local setup."
                ),
            )

    def generate(
        self,
        prompt: str,
        *,
        test_case: dict[str, Any] | None = None,
        repetition: int = 1,
        temperature: float = 0.0,
        max_tokens: int = 512,
        timeout_seconds: float = 60.0,
    ) -> ProviderResponse:
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model_name,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        start = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                r = client.post(url, json=payload)
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                r.raise_for_status()
                data = r.json()
                text = data.get("response", "")
                eval_count = data.get("eval_count")
                eval_dur_ns = data.get("eval_duration")
                provider_ms = (eval_dur_ns / 1e6) if eval_dur_ns else None
                tps = (eval_count / (eval_dur_ns / 1e9)) if (eval_count and eval_dur_ns and eval_dur_ns > 0) else None
                return ProviderResponse(
                    text=text,
                    latency_ms=round(elapsed_ms, 2),
                    provider_inference_ms=round(provider_ms, 2) if provider_ms else None,
                    tokens_per_sec=round(tps, 2) if tps else None,
                    tokens_output=int(eval_count) if eval_count is not None else None,
                    raw_meta={"ollama_model": data.get("model"), "done_reason": data.get("done_reason")},
                )
        except httpx.TimeoutException:
            return ProviderResponse(
                text="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                timed_out=True,
                error_message=f"Ollama request timed out after {timeout_seconds}s.",
            )
        except Exception as exc:
            return ProviderResponse(
                text="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_message=f"Ollama error: {exc}",
            )

    def estimate_usage_note(self, num_requests: int) -> str:
        return f"{num_requests} local request(s) to Ollama ({self.model_name}) — free, uses your CPU/RAM/GPU."
