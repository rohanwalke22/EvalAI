"""Optional OpenAI-compatible custom endpoint adapter (e.g., LM Studio, vLLM, or documented compatible API)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from backend.providers.base import ConnectionCheckResult, ProviderAdapter, ProviderResponse


class OpenAICompatibleAdapter(ProviderAdapter):
    provider_type = "openai_compatible"

    def check_connection(self, timeout_seconds: float = 8.0) -> ConnectionCheckResult:
        if not self.base_url:
            return ConnectionCheckResult(
                ok=False,
                status="error",
                message="Base URL is required for an OpenAI-compatible endpoint.",
                guidance="Verify the endpoint officially supports /models and /chat/completions, and check pricing/privacy terms.",
            )
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                r = client.get(f"{self.base_url}/models", headers=headers)
                r.raise_for_status()
                models = [m["id"] for m in r.json().get("data", []) if "id" in m][:40]
                return ConnectionCheckResult(
                    ok=True,
                    status="connected",
                    message=f"Connected to OpenAI-compatible endpoint ({self.base_url}).",
                    models=models,
                )
        except Exception as exc:
            return ConnectionCheckResult(
                ok=False,
                status="error",
                message=f"Endpoint check failed: {type(exc).__name__}",
                guidance="Confirm the server is running and supports the OpenAI Chat Completions format.",
            )

    def generate(
        self,
        prompt: str,
        *,
        test_case: dict[str, Any] | None = None,
        repetition: int = 1,
        temperature: float = 0.0,
        max_tokens: int = 512,
        timeout_seconds: float = 30.0,
    ) -> ProviderResponse:
        if not self.base_url:
            return ProviderResponse(text="", error_message="Base URL missing.")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        start = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                r = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": self.model_name,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                    },
                )
                elapsed = (time.perf_counter() - start) * 1000.0
                if r.status_code >= 400:
                    return ProviderResponse(
                        text="",
                        latency_ms=round(elapsed, 2),
                        error_message=f"Endpoint HTTP {r.status_code}: {r.text[:200]}",
                    )
                data = r.json()
                text = data["choices"][0]["message"]["content"]
                out_toks = (data.get("usage") or {}).get("completion_tokens")
                tps = round(out_toks / (elapsed / 1000.0), 2) if out_toks and elapsed > 0 else None
                return ProviderResponse(
                    text=text,
                    latency_ms=round(elapsed, 2),
                    tokens_output=out_toks,
                    tokens_per_sec=tps,
                    raw_meta={"provider": "openai_compatible", "endpoint": self.base_url},
                )
        except httpx.TimeoutException:
            return ProviderResponse(
                text="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                timed_out=True,
                error_message=f"Custom endpoint timed out after {timeout_seconds}s.",
            )
        except Exception as exc:
            return ProviderResponse(
                text="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_message=f"Custom endpoint error: {type(exc).__name__}",
            )

    def estimate_usage_note(self, num_requests: int) -> str:
        return f"{num_requests} request(s) to custom endpoint {self.base_url}. Verify costs & compatibility before running."
