"""Manual response mode adapter — zero API key, zero cost, works with any AI model."""

from __future__ import annotations

from typing import Any

from backend.providers.base import ConnectionCheckResult, ProviderAdapter, ProviderResponse


class ManualAdapter(ProviderAdapter):
    provider_type = "manual"

    def check_connection(self, timeout_seconds: float = 8.0) -> ConnectionCheckResult:
        return ConnectionCheckResult(
            ok=True,
            status="manual",
            message="Manual response mode ready. Paste responses from any AI model (including ChatGPT, Claude, Gemini, Microsoft Copilot, or GitHub Copilot) for rubric scoring.",
            models=[self.model_name or "manual-model"],
            guidance="No API key required. Note: manual mode cannot measure true API latency or internal resource usage.",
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
        return ProviderResponse(
            text="",
            latency_ms=None,
            error_message="Manual mode requires pasted user responses via the Manual Evaluation workflow.",
        )

    def estimate_usage_note(self, num_requests: int) -> str:
        return f"{num_requests} manual response(s) to paste — zero API cost."
