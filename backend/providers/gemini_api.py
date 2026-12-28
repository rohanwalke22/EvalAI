"""Optional official Google Gemini API adapter (disabled by default; user-supplied API key required)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from backend.providers.base import ConnectionCheckResult, ProviderAdapter, ProviderResponse


class GeminiAdapter(ProviderAdapter):
    provider_type = "gemini"

    def __init__(self, model_name: str, base_url: str = "", api_key: str | None = None) -> None:
        super().__init__(
            model_name=model_name or "gemini-2.0-flash",
            base_url=base_url or "https://generativelanguage.googleapis.com/v1beta",
            api_key=api_key,
        )

    def check_connection(self, timeout_seconds: float = 8.0) -> ConnectionCheckResult:
        if not self.api_key:
            return ConnectionCheckResult(
                ok=False,
                status="auth_error",
                message="No Google Gemini API key configured.",
                guidance="Add your key in Model Connections or set GEMINI_API_KEY. Free quotas can change and are not guaranteed.",
            )
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                r = client.get(f"{self.base_url}/models", params={"key": self.api_key})
                if r.status_code in (401, 403):
                    return ConnectionCheckResult(ok=False, status="auth_error", message="Gemini API key was rejected.")
                r.raise_for_status()
                models = [
                    m["name"].replace("models/", "")
                    for m in r.json().get("models", [])
                    if "generateContent" in (m.get("supportedGenerationMethods") or [])
                ][:40]
                return ConnectionCheckResult(ok=True, status="connected", message="Connected to official Google Gemini API.", models=models)
        except Exception as exc:
            return ConnectionCheckResult(ok=False, status="error", message=f"Gemini connection check failed: {type(exc).__name__}")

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
            return ProviderResponse(text="", error_message="Google Gemini API key missing.")
        start = time.perf_counter()
        try:
            model = self.model_name.replace("models/", "")
            url = f"{self.base_url}/models/{model}:generateContent"
            with httpx.Client(timeout=timeout_seconds) as client:
                r = client.post(
                    url,
                    params={"key": self.api_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": temperature,
                            "maxOutputTokens": max_tokens,
                        },
                    },
                )
                elapsed = (time.perf_counter() - start) * 1000.0
                if r.status_code >= 400:
                    return ProviderResponse(
                        text="",
                        latency_ms=round(elapsed, 2),
                        error_message=f"Gemini API HTTP {r.status_code}: {r.text[:200]}",
                    )
                data = r.json()
                cands = data.get("candidates") or []
                parts = cands[0].get("content", {}).get("parts", []) if cands else []
                text = "".join(p.get("text", "") for p in parts)
                out_toks = (data.get("usageMetadata") or {}).get("candidatesTokenCount")
                tps = round(out_toks / (elapsed / 1000.0), 2) if out_toks and elapsed > 0 else None
                return ProviderResponse(
                    text=text,
                    latency_ms=round(elapsed, 2),
                    tokens_output=out_toks,
                    tokens_per_sec=tps,
                    raw_meta={"provider": "gemini", "model": model},
                )
        except httpx.TimeoutException:
            return ProviderResponse(
                text="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                timed_out=True,
                error_message=f"Gemini API timed out after {timeout_seconds}s.",
            )
        except Exception as exc:
            return ProviderResponse(
                text="",
                latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_message=f"Gemini API error: {type(exc).__name__}",
            )

    def estimate_usage_note(self, num_requests: int) -> str:
        return f"{num_requests} EXTERNAL API call(s) to Google Gemini ({self.model_name}). Verify quota/billing before running."
