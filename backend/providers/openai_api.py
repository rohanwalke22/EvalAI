"""Optional official OpenAI API adapter (disabled by default; user-supplied API key required)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from backend.providers.base import ConnectionCheckResult, ProviderAdapter, ProviderResponse


class OpenAIAdapter(ProviderAdapter):
    provider_type = "openai"

    def __init__(self, model_name: str, base_url: str = "", api_key: str | None = None) -> None:
        super().__init__(
            model_name=model_name or "gpt-4o-mini",
            base_url=base_url or "https://api.openai.com/v1",
            api_key=api_key,
        )

    def check_connection(self, timeout_seconds: float = 8.0) -> ConnectionCheckResult:
        if not self.api_key:
            return ConnectionCheckResult(
                ok=False,
                status="auth_error",
                message="No OpenAI API key configured.",
                guidance="Add your key in Model Connections or set OPENAI_API_KEY. Note: ChatGPT web subscription does NOT grant API access, and API calls may incur charges.",
            )
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                r = client.get(
                    f"{self.base_url}/models",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
                if r.status_code == 401:
                    return ConnectionCheckResult(ok=False, status="auth_error", message="OpenAI API key was rejected (HTTP 401).")
                r.raise_for_status()
                models = sorted([m["id"] for m in r.json().get("data", []) if "id" in m])[:50]
                return ConnectionCheckResult(ok=True, status="connected", message="Connected to official OpenAI API.", models=models)
        except Exception as exc:
            return ConnectionCheckResult(ok=False, status="error", message=f"OpenAI connection check failed: {type(exc).__name__}")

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
            return ProviderResponse(text="", error_message="OpenAI API key missing.")
        start = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                r = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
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
                        error_message=f"OpenAI API HTTP {r.status_code}: {r.text[:200]}",
                    )
                data = r.json()
                text = data["choices"][0]["message"]["content"]
                usage = data.get("usage") or {}
                out_toks = usage.get("completion_tokens")
                tps = round(out_toks / (elapsed / 1000.0), 2) if out_toks and elapsed > 0 else None
                return ProviderResponse(
                    text=text,
                    latency_ms=round(elapsed, 2),
                    tokens_output=out_toks,
                    tokens_per_sec=tps,
                    raw_meta={"provider": "openai", "model": data.get("model", self.model_name)},
                )
        except httpx.TimeoutException:
            return ProviderResponse(
                text="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                timed_out=True,
                error_message=f"OpenAI API timed out after {timeout_seconds}s.",
            )
        except Exception as exc:
            return ProviderResponse(
                text="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_message=f"OpenAI API error: {type(exc).__name__}",
            )

    def estimate_usage_note(self, num_requests: int) -> str:
        return f"{num_requests} EXTERNAL API call(s) to OpenAI ({self.model_name}). May incur API charges!"
