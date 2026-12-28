"""Abstract base class and response datatypes for EvalAI provider adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ProviderResponse:
    text: str
    latency_ms: float | None = None
    ttft_ms: float | None = None
    provider_inference_ms: float | None = None
    tokens_per_sec: float | None = None
    tokens_output: int | None = None
    timed_out: bool = False
    error_message: str = ""
    raw_meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConnectionCheckResult:
    ok: bool
    status: str  # "connected" | "offline" | "auth_error" | "manual" | "demo" | "error"
    message: str
    models: list[str] = field(default_factory=list)
    guidance: str = ""


class ProviderAdapter(ABC):
    """Unified interface for all model providers so new ones can be added cleanly."""

    provider_type: str = "base"

    def __init__(
        self,
        model_name: str,
        base_url: str = "",
        api_key: str | None = None,
    ) -> None:
        self.model_name = model_name
        self.base_url = base_url.rstrip("/") if base_url else ""
        self.api_key = api_key

    @abstractmethod
    def check_connection(self, timeout_seconds: float = 8.0) -> ConnectionCheckResult:
        """Verify provider reachability and credentials without making paid generation calls."""

    @abstractmethod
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
        """Send a single prompt and return standardized response + timing metrics."""

    def estimate_usage_note(self, num_requests: int) -> str:
        return f"{num_requests} request(s) to {self.provider_type} ({self.model_name})."
