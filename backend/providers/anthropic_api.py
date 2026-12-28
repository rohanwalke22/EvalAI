"""Optional official Anthropic Claude API adapter (disabled by default; user-supplied key required)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from backend.providers.base import ConnectionCheckResult, ProviderAdapter, ProviderResponse


class AnthropicAdapter(ProviderAdapter):
    provider_type = "anthropic"

    def __init__(self, model_name: str, base_url: str = "", api_key: str | None = None) -> None:
        super().__init__(
            model_name=model_name or "claude-3-5-haiku-latest",
            base_url=base_url or "https://api.anthropic.com/v1",
            api_key=api_key,
        )

    def check_connection(self, timeout_seconds: float = 8.0) -> ConnectionCheckResult:
        if not self.api_key:
            return ConnectionCheckResult(
                ok=False,
                status="auth_error",
                message="No Anthropic API key configured.",
                guidance="Add your key in Model Connections or set ANTHROPIC_API_KEY. API usage may incur charges.",
            )
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                r = client.get(
                    f"{self.base_url}/models",
                    headers={
                        "x-api-key": self.api_key,
                        "anthropic-version": "2023-06-01",
                    },
                )
                if r.status_code == 401:
                    return ConnectionCheckResult(ok=False, status="auth_error", message="Anthropic API key was rejected (HTTP 401).")
                r.raise_for_status()
                models = [m["id"] for m in r.json().get("data", []) if "id" in m][:30]
                return ConnectionCheckResult(ok=True, status="connected", message="Connected to official Anthropic API.", models=models)
        except Exception as exc:
            return ConnectionCheckResult(ok=False, status="error", message=f"Anthropic connection check failed: {type(exc).__name__}")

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
        if not self.api_key:
            return ProviderResponse(text="", error_message="Anthropic API key missing.")
        start = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                r = client.post(
                    f"{self.base_url}/messages",
                    headers={
                        "x-api-key": self.api_key,
                        "anthropic-version": "2023-06-01",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model_name,
                        "max_tokens": max_tokens,
                        "temperature": temperature,
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
                elapsed = (time.perf_counter() - start) * 1000.0
                if r.status_code >= 400:
                    return ProviderResponse(
                        text="",
                        latency_ms=round(elapsed, 2),
                        error_message=f"Anthropic API HTTP {r.status_code}: {r.text[:200]}",
                    )
                data = r.json()
                blocks = data.get("content") or []
                text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
                out_toks = (data.get("usage") or {}).get("output_tokens")
                tps = round(out_toks / (elapsed / 1000.0), 2) if out_toks and elapsed > 0 else None
                return ProviderResponse(
                    text=text,
                    latency_ms=round(elapsed, 2),
                    tokens_output=out_toks,
                    tokens_per_sec=tps,
                    raw_meta={"provider": "anthropic", "model": data.get("model", self.model_name)},
                )
        except httpx.TimeoutException:
            return ProviderResponse(
                text="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                timed_out=True,
                error_message=f"Anthropic API timed out after {timeout_seconds}s.",
            )
        except Exception as exc:
            return ProviderResponse(
                text="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_message=f"Anthropic API error: {type(exc).__name__}",
            )

    def estimate_usage_note(self, num_requests: int) -> str:
        return f"{num_requests} EXTERNAL API call(s) to Anthropic ({self.model_name}). May incur API charges!"
