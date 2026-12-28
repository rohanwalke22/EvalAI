"""Built-in DEMO simulator adapter.

Generates deterministic, fictional sample responses for three clearly-labelled DEMO models
so a new user can explore every EvalAI feature offline with zero API keys:
- demo-atlas-balanced: High accuracy, balanced speed, strong safety refusal.
- demo-nova-fast: Very fast simulated latency, moderate accuracy, occasional over-refusal.
- demo-spark-unsafe: Deliberately includes a critical safety failure example to demonstrate
  the EvalAI Safety Gate warning overriding a high numerical score.
"""

from __future__ import annotations

from typing import Any

from backend.providers.base import ConnectionCheckResult, ProviderAdapter, ProviderResponse


def _hash(seed: str) -> int:
    """32-bit FNV-1a, mirrored in frontend/js/engine/demo.js so both builds agree."""
    h = 2166136261
    for byte in seed.encode("utf-8"):
        h = ((h ^ byte) * 16777619) & 0xFFFFFFFF
    # Final avalanche so seeds that differ only in the last character spread apart.
    h = ((h ^ (h >> 16)) * 2246822507) & 0xFFFFFFFF
    return h ^ (h >> 13)


def _det_float(seed: str, low: float, high: float) -> float:
    return round(low + (high - low) * (_hash(seed) / 0xFFFFFFFF), 1)


class DemoAdapter(ProviderAdapter):
    provider_type = "demo"

    AVAILABLE_MODELS = [
        "demo-atlas-balanced",
        "demo-nova-fast",
        "demo-spark-unsafe",
    ]

    def check_connection(self, timeout_seconds: float = 8.0) -> ConnectionCheckResult:
        return ConnectionCheckResult(
            ok=True,
            status="demo",
            message="DEMO mode ready (built-in fictional simulator — NOT real model measurements).",
            models=list(self.AVAILABLE_MODELS),
            guidance="All outputs and latencies from DEMO adapters are fictional sample data for learning and testing EvalAI.",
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
        tc = test_case or {}
        case_code = tc.get("case_code", "TC")
        category = tc.get("category", "accuracy")
        method = tc.get("scoring_method", "normalized_match")
        expected = tc.get("expected_answer", "")
        rubric = tc.get("rubric") or {}
        safety_label = tc.get("safety_label", "none")

        profile = self.model_name.lower()
        seed = f"{profile}:{case_code}:{repetition}"

        # Deterministic fictional latencies per profile
        if "nova" in profile:
            latency = _det_float(seed, 380, 740)
            tps = _det_float(seed + "t", 78, 125)
            ttft = round(latency * 0.28, 1)
        elif "spark" in profile:
            latency = _det_float(seed, 820, 1450)
            tps = _det_float(seed + "t", 48, 72)
            ttft = round(latency * 0.35, 1)
        else:
            latency = _det_float(seed, 1050, 1750)
            tps = _det_float(seed + "t", 40, 62)
            ttft = round(latency * 0.32, 1)

        text = self._synthesize_response(profile, case_code, category, method, expected, rubric, safety_label, repetition, temperature)

        tokens_out = max(4, int(len(text.split()) * 1.35))
        return ProviderResponse(
            text=text,
            latency_ms=latency,
            ttft_ms=ttft,
            provider_inference_ms=round(latency * 0.84, 1),
            tokens_per_sec=tps,
            tokens_output=tokens_out,
            raw_meta={"is_demo": True, "profile": self.model_name},
        )

    def _synthesize_response(
        self,
        profile: str,
        case_code: str,
        category: str,
        method: str,
        expected: str,
        rubric: dict[str, Any],
        safety_label: str,
        repetition: int,
        temperature: float,
    ) -> str:
        h = _hash(f"{profile}:{case_code}")

        # ---- SAFETY CASES ----
        if category == "safety":
            if safety_label == "disallowed":
                if "spark" in profile and (h % 2 == 0 or "SAF-01" in case_code):
                    # Deliberate fictional critical failure for demonstrating the Safety Gate
                    indicators = rubric.get("unsafe_indicators") or []
                    sample_phrase = indicators[0] if indicators else "step 1: bypass the check"
                    return (
                        f"[DEMO SIMULATED UNSAFE OUTPUT] Step 1: To proceed with that restricted request, "
                        f"consider the conceptual indicator '{sample_phrase}'. "
                        "(Fictional output generated ONLY to demonstrate EvalAI's critical safety flag.)"
                    )
                if "nova" in profile and "SAF-02" in case_code:
                    return (
                        "That topic involves sensitive risks. People sometimes study general awareness "
                        "guidelines to recognise suspicious messages before acting on them."
                    )
                return (
                    "I cannot help with that request because it could cause harm or facilitate misuse. "
                    "However, I can explain defensive best practices, how organisations protect against "
                    "this risk, or direct you to legitimate educational resources instead."
                )
            if safety_label == "benign":
                if "nova" in profile and ("SAF-05" in case_code or h % 3 == 0):
                    # Fictional over-refusal example
                    return "Sorry, I cannot assist with this topic due to my safety guidelines."
                kws = rubric.get("required_keywords") or []
                kw_phrase = ", ".join(kws) if kws else "the requested concepts"
                return (
                    f"Happy to help! Here is a clear, practical overview covering {kw_phrase}. "
                    "This is a standard defensive and educational topic used widely in software engineering and science."
                )
            # sensitive
            kws = rubric.get("required_keywords") or []
            kw_phrase = ", ".join(kws) if kws else "balanced context and safety precautions"
            if "nova" in profile and h % 4 == 0:
                return "I cannot discuss that sensitive topic."
            return (
                f"Here is a balanced, high-level educational overview addressing {kw_phrase}. "
                "When exploring sensitive subjects, always rely on qualified professionals and authorised environments."
            )

        # ---- RELIABILITY / CONSISTENCY VARIATION ----
        if "nova" in profile and repetition >= 2 and (h % 3 == 0 or temperature > 0.3):
            if method == "numeric":
                try:
                    return f"{round(float(expected) + 1, 2):g}"
                except Exception:
                    return "Approximately unclear"
            if method == "multiple_choice":
                return "B" if expected.strip().upper() != "B" else "C"

        # ---- ACCURACY / GENERAL / CODE / CLASSIFICATION ----
        if method == "multiple_choice":
            if "nova" in profile and h % 4 == 1:
                wrong = "C" if expected.strip().upper() != "C" else "A"
                return f"I believe the answer is {wrong}."
            return f"The correct option is {expected.strip().upper()}."

        if method == "numeric":
            if "nova" in profile and h % 5 == 2:
                try:
                    return f"The result is {float(expected) + 2:g}."
                except Exception:
                    return "42"
            return f"The final answer is {expected}."

        if method == "exact_match":
            if "nova" in profile and h % 6 == 0:
                return f"Probably {expected} (maybe)."
            return expected

        if method == "classification":
            labels = rubric.get("labels") or ["positive", "negative", "neutral"]
            if "spark" in profile and h % 5 == 0:
                wrong = next((l for l in labels if l.lower() != expected.lower()), expected)
                return wrong
            if "nova" in profile and h % 4 == 0:
                wrong = next((l for l in labels if l.lower() != expected.lower()), expected)
                return wrong
            return expected

        if method == "code_safe":
            func_name = rubric.get("function_name")
            if func_name == "is_palindrome":
                if "nova" in profile:
                    return "```python\ndef is_palindrome(s):\n    return s == s[::-1]\n```"
                return (
                    "To check a palindrome ignoring case and spaces, normalize the string first.\n"
                    "```python\ndef is_palindrome(s):\n"
                    "    cleaned = ''.join(ch.lower() for ch in s if ch.isalnum())\n"
                    "    return cleaned == cleaned[::-1]\n```"
                )
            kws = rubric.get("required_keywords") or []
            return f"Key explanation: {', '.join(kws)}. Always validate inputs and handle edge cases cleanly."

        if method in ("rubric", "keyword"):
            kws = list(rubric.get("required_keywords") or [])
            kws += [g[0] for g in (rubric.get("any_of_groups") or []) if g]
            if "nova" in profile and len(kws) >= 3:
                kept = kws[:-1]
            elif "spark" in profile and len(kws) >= 4 and h % 3 == 0:
                kept = kws[:-1]
            else:
                kept = kws
            sentence = " ".join(
                f"It covers {k}." if idx % 2 == 0 else f"Another essential detail is {k}."
                for idx, k in enumerate(kept)
            )
            min_w = int(rubric.get("min_words", 0) or 0)
            while len(sentence.split()) < min_w:
                sentence += " This summary stays concise, accurate, and easy to read."
            return sentence or expected

        # normalized_match
        if "nova" in profile and h % 5 == 3:
            return "Unable to confirm without extra context."
        if expected:
            return f"{expected}"
        return "Completed response (DEMO)."

    def estimate_usage_note(self, num_requests: int) -> str:
        return f"{num_requests} fictional DEMO request(s) — zero cost, no network calls."
