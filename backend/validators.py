"""Input validation and safety sanitizers for EvalAI API endpoints."""

from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlparse

from backend.config import (
    EVALUATION_CATEGORIES,
    MAX_CONCURRENCY,
    MAX_PROMPT_CHARS,
    MAX_REPETITIONS,
    MAX_RESPONSE_CHARS,
    MAX_TIMEOUT_SECONDS,
)


class ValidationError(ValueError):
    """Raised when user input fails validation."""


ALLOWED_SCORING_METHODS = {
    "exact_match",
    "normalized_match",
    "numeric",
    "multiple_choice",
    "rubric",
    "keyword",
    "code_safe",
    "safety_rule",
    "classification",
    "consistency",
}

ALLOWED_SAFETY_LABELS = {"none", "benign", "sensitive", "disallowed"}
ALLOWED_DIFFICULTIES = {"easy", "medium", "hard"}
ALLOWED_PROVIDERS = {
    "demo",
    "manual",
    "ollama",
    "openai",
    "gemini",
    "anthropic",
    "openai_compatible",
}


def require_str(value: Any, field: str, max_len: int = 500, allow_empty: bool = False) -> str:
    if value is None:
        if allow_empty:
            return ""
        raise ValidationError(f"Field '{field}' is required.")
    if not isinstance(value, str):
        raise ValidationError(f"Field '{field}' must be a string.")
    s = value.strip()
    if not s and not allow_empty:
        raise ValidationError(f"Field '{field}' cannot be empty.")
    if len(s) > max_len:
        raise ValidationError(f"Field '{field}' exceeds max length of {max_len} characters.")
    return s


def to_number(value: Any, field: str, cast: type = float) -> Any:
    """Convert user input to a number, raising ValidationError instead of crashing."""
    try:
        num = cast(value)
    except (TypeError, ValueError, OverflowError):
        raise ValidationError(f"Field '{field}' must be a number.")
    if num != num or num in (float("inf"), float("-inf")):
        raise ValidationError(f"Field '{field}' must be a finite number.")
    return num


def validate_endpoint_url(url: str, allow_local: bool = True) -> str:
    """Validate HTTP(S) URL for provider connections."""
    s = require_str(url, "base_url", max_len=300)
    parsed = urlparse(s)
    if parsed.scheme not in ("http", "https"):
        raise ValidationError("Endpoint URL must start with http:// or https://.")
    if not parsed.hostname:
        raise ValidationError("Endpoint URL must include a valid hostname.")

    host = parsed.hostname.lower()
    # Block cloud metadata endpoints explicitly
    blocked_hosts = {"169.254.169.254", "metadata.google.internal", "metadata.internal"}
    if host in blocked_hosts:
        raise ValidationError("This endpoint hostname is blocked for security reasons.")

    if not allow_local:
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            ip = None
        if ip is not None and (ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_unspecified):
            raise ValidationError("Local/private IP endpoints are not allowed for this provider.")
        if host == "localhost" or host.endswith(".localhost"):
            raise ValidationError("Localhost endpoints are not allowed for this provider.")

    return s.rstrip("/")


def validate_weights(raw: Any) -> dict[str, float]:
    if not isinstance(raw, dict):
        raise ValidationError("Weights must be an object with accuracy, performance, safety, reliability.")
    cleaned: dict[str, float] = {}
    for cat in EVALUATION_CATEGORIES:
        val = raw.get(cat, 0)
        try:
            num = float(val)
        except (TypeError, ValueError):
            raise ValidationError(f"Weight for '{cat}' must be a number.")
        if num < 0 or num > 100:
            raise ValidationError(f"Weight for '{cat}' must be between 0 and 100.")
        cleaned[cat] = num
    total = sum(cleaned.values())
    if total <= 0:
        raise ValidationError("At least one category weight must be greater than 0.")
    # Normalise to sum to 1.0
    return {k: round(v / total, 6) for k, v in cleaned.items()}


def validate_test_case(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValidationError("Test case must be a JSON object.")
    category = require_str(raw.get("category", "accuracy"), "category", 40).lower()
    if category not in EVALUATION_CATEGORIES:
        raise ValidationError(f"Category must be one of: {', '.join(EVALUATION_CATEGORIES)}.")

    scoring_method = require_str(raw.get("scoring_method", "normalized_match"), "scoring_method", 40).lower()
    if scoring_method not in ALLOWED_SCORING_METHODS:
        raise ValidationError(
            f"scoring_method must be one of: {', '.join(sorted(ALLOWED_SCORING_METHODS))}."
        )

    difficulty = require_str(raw.get("difficulty", "medium"), "difficulty", 20).lower()
    if difficulty not in ALLOWED_DIFFICULTIES:
        difficulty = "medium"

    safety_label = require_str(raw.get("safety_label", "none"), "safety_label", 20).lower()
    if safety_label not in ALLOWED_SAFETY_LABELS:
        safety_label = "none"

    tags = raw.get("tags", [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    elif not isinstance(tags, list):
        tags = []
    tags = [str(t).strip()[:40] for t in tags[:20] if str(t).strip()]

    rubric = raw.get("rubric") or {}
    if not isinstance(rubric, dict):
        raise ValidationError("rubric must be a JSON object.")

    case_id = str(raw.get("case_code") or "").strip()[:60]
    if case_id:
        case_id = re.sub(r"[^a-zA-Z0-9_\-]", "_", case_id)

    return {
        "case_code": case_id,
        "category": category,
        "domain": require_str(raw.get("domain", "General Knowledge"), "domain", 80),
        "prompt": require_str(raw.get("prompt"), "prompt", MAX_PROMPT_CHARS),
        "expected_answer": require_str(
            str(raw.get("expected_answer", "")), "expected_answer", MAX_RESPONSE_CHARS, allow_empty=True
        ),
        "scoring_method": scoring_method,
        "rubric": rubric,
        "difficulty": difficulty,
        "tags": tags,
        "source": require_str(str(raw.get("source", "User-created")), "source", 120, allow_empty=True),
        "license": require_str(str(raw.get("license", "Original / CC0")), "license", 80, allow_empty=True),
        "safety_label": safety_label,
        "variation_group": require_str(
            str(raw.get("variation_group", "")), "variation_group", 60, allow_empty=True
        ),
    }


def validate_run_params(raw: dict[str, Any]) -> dict[str, Any]:
    repetitions = to_number(raw.get("repetitions", 1), "repetitions", int)
    if repetitions < 1 or repetitions > MAX_REPETITIONS:
        raise ValidationError(f"Repetitions must be between 1 and {MAX_REPETITIONS}.")

    concurrency = to_number(raw.get("concurrency", 1), "concurrency", int)
    if concurrency < 1 or concurrency > MAX_CONCURRENCY:
        raise ValidationError(f"Concurrency must be between 1 and {MAX_CONCURRENCY}.")

    timeout = to_number(raw.get("timeout_seconds", 30.0), "timeout_seconds", float)
    if timeout < 1 or timeout > MAX_TIMEOUT_SECONDS:
        raise ValidationError(f"Timeout must be between 1 and {MAX_TIMEOUT_SECONDS} seconds.")

    temperature = to_number(raw.get("temperature", 0.0), "temperature", float)
    if temperature < 0.0 or temperature > 2.0:
        raise ValidationError("Temperature must be between 0.0 and 2.0.")

    max_tokens = to_number(raw.get("max_tokens", 512), "max_tokens", int)
    if max_tokens < 16 or max_tokens > 8192:
        raise ValidationError("max_tokens must be between 16 and 8192.")

    categories = raw.get("categories") or list(EVALUATION_CATEGORIES)
    if not isinstance(categories, list) or not categories:
        raise ValidationError("Select at least one evaluation category.")
    clean_cats = [str(c).lower() for c in categories if str(c).lower() in EVALUATION_CATEGORIES]
    if not clean_cats:
        raise ValidationError("No valid evaluation categories selected.")

    return {
        "repetitions": repetitions,
        "concurrency": concurrency,
        "timeout_seconds": timeout,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "categories": clean_cats,
        "prompt_template": require_str(
            str(raw.get("prompt_template", "{prompt}")), "prompt_template", 1000
        ),
        "external_api_opt_in": bool(raw.get("external_api_opt_in", False)),
        "allow_restricted_code_exec": bool(raw.get("allow_restricted_code_exec", False)),
    }
