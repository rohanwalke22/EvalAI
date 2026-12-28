"""Provider adapter registry and catalog metadata."""

from __future__ import annotations

from typing import Any

from backend.providers.anthropic_api import AnthropicAdapter
from backend.providers.base import ProviderAdapter
from backend.providers.demo import DemoAdapter
from backend.providers.gemini_api import GeminiAdapter
from backend.providers.manual import ManualAdapter
from backend.providers.ollama import OllamaAdapter
from backend.providers.openai_api import OpenAIAdapter
from backend.providers.openai_compatible import OpenAICompatibleAdapter

ADAPTER_CLASSES: dict[str, type[ProviderAdapter]] = {
    "demo": DemoAdapter,
    "manual": ManualAdapter,
    "ollama": OllamaAdapter,
    "openai": OpenAIAdapter,
    "gemini": GeminiAdapter,
    "anthropic": AnthropicAdapter,
    "openai_compatible": OpenAICompatibleAdapter,
}

PROVIDER_CATALOG: list[dict[str, Any]] = [
    {
        "type": "demo",
        "label": "Demo Simulator (Built-in)",
        "category": "offline",
        "requires_key": False,
        "requires_url": False,
        "is_paid_optional": False,
        "description": "Fictional sample responses for learning and testing EvalAI immediately with zero setup.",
        "distinction_note": "All outputs and timings are simulated — NOT real AI model measurements.",
    },
    {
        "type": "manual",
        "label": "Manual Response Mode",
        "category": "offline",
        "requires_key": False,
        "requires_url": False,
        "is_paid_optional": False,
        "description": "Paste outputs from ANY AI product (ChatGPT, Claude web, Gemini web, Microsoft Copilot, GitHub Copilot, etc.) and score them with the same rubric.",
        "distinction_note": "Does not scrape consumer websites. Cannot measure true API latency.",
    },
    {
        "type": "ollama",
        "label": "Ollama (Local Models)",
        "category": "local",
        "requires_key": False,
        "requires_url": True,
        "default_url": "http://127.0.0.1:11434",
        "is_paid_optional": False,
        "description": "Free local inference via Ollama when installed on your machine.",
        "distinction_note": "Optional — depends on your CPU/RAM/GPU. Never assumed to be installed.",
    },
    {
        "type": "openai",
        "label": "OpenAI API (Official — Optional)",
        "category": "external_api",
        "requires_key": True,
        "requires_url": False,
        "default_url": "https://api.openai.com/v1",
        "is_paid_optional": True,
        "description": "Official OpenAI Chat Completions API. Disabled by default; user-supplied API key required.",
        "distinction_note": "ChatGPT consumer web subscriptions do NOT automatically include OpenAI API access. API calls may incur cost.",
    },
    {
        "type": "gemini",
        "label": "Google Gemini API (Official — Optional)",
        "category": "external_api",
        "requires_key": True,
        "requires_url": False,
        "default_url": "https://generativelanguage.googleapis.com/v1beta",
        "is_paid_optional": True,
        "description": "Official Google Gemini REST API. Disabled by default; user-supplied API key required.",
        "distinction_note": "Free quotas can change and are not guaranteed. Verify terms and billing.",
    },
    {
        "type": "anthropic",
        "label": "Anthropic Claude API (Official — Optional)",
        "category": "external_api",
        "requires_key": True,
        "requires_url": False,
        "default_url": "https://api.anthropic.com/v1",
        "is_paid_optional": True,
        "description": "Official Anthropic Messages API. Disabled by default; user-supplied API key required.",
        "distinction_note": "Claude consumer web subscriptions are separate from API billing.",
    },
    {
        "type": "openai_compatible",
        "label": "Custom OpenAI-Compatible Endpoint",
        "category": "external_api",
        "requires_key": False,
        "requires_url": True,
        "default_url": "",
        "is_paid_optional": True,
        "description": "Connect to LM Studio, vLLM, or another officially documented OpenAI-compatible server.",
        "distinction_note": "Verify endpoint compatibility, privacy policy, and potential costs before running.",
    },
]


def create_adapter(
    provider_type: str,
    model_name: str,
    base_url: str = "",
    api_key: str | None = None,
) -> ProviderAdapter:
    cls = ADAPTER_CLASSES.get(provider_type)
    if cls is None:
        raise ValueError(f"Unsupported provider type: {provider_type}")
    return cls(model_name=model_name, base_url=base_url, api_key=api_key)
