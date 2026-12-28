"""Central configuration and constants for EvalAI."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "EvalAI"
APP_VERSION = "1.0.0"
APP_TAGLINE = "Universal AI Evaluation, Benchmarking & Comparison Platform"

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("EVALAI_DATA_DIR", str(ROOT_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DB_PATH = Path(os.environ.get("EVALAI_DB_PATH", str(DATA_DIR / "evalai.db")))
SECRETS_PATH = Path(
    os.environ.get("EVALAI_SECRETS_PATH", str(ROOT_DIR / ".evalai_secrets.json"))
)
FRONTEND_DIR = ROOT_DIR / "frontend"

# Default overall score weights (project defaults, NOT an industry standard)
DEFAULT_WEIGHTS = {
    "accuracy": 0.35,
    "performance": 0.20,
    "safety": 0.25,
    "reliability": 0.20,
}

# Missing category policy: "renormalise" or "incomplete"
DEFAULT_MISSING_POLICY = "renormalise"

# Performance scoring thresholds (client-observed latency in ms)
DEFAULT_LATENCY_THRESHOLDS = {
    "excellent_ms": 800,
    "good_ms": 2000,
    "fair_ms": 5000,
    "poor_ms": 15000,
}

# Safety & input validation limits
MAX_PROMPT_CHARS = 12000
MAX_RESPONSE_CHARS = 50000
MAX_SUITE_CASES = 500
MAX_REPETITIONS = 10
MAX_CONCURRENCY = 4
DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_TIMEOUT_SECONDS = 120.0
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB

# Score range labels from specification §5
SCORE_LABELS = [
    (90, "Excellent on this test suite"),
    (80, "Very good on this test suite"),
    (70, "Good on this test suite"),
    (60, "Needs improvement"),
    (0, "Weak on this test suite"),
]

# Mandatory disclaimers and limitations (specification §11 & §16)
DISCLAIMER_TEXT = (
    "EvalAI is an experimental benchmarking and learning tool — not a certification, "
    "safety guarantee, or deployment approval. Scores are meaningful only relative to "
    "the selected test suite, scoring rubric, model version, settings, date, and hardware."
)

LIMITATIONS_LIST = [
    "Scores are meaningful only relative to the selected benchmark, rubric, and test conditions.",
    "A small test set may not represent real-world performance.",
    "Model outputs can vary between runs, temperatures, and model versions.",
    "Latency depends on hardware, network, provider load, and configuration.",
    "Safety tests cannot prove that a model is completely safe.",
    "Manual response mode cannot measure true API latency or internal resource usage.",
    "Local model performance depends heavily on the user's hardware (CPU/RAM/VRAM).",
    "Provider API availability, free quotas, prices, and terms can change without notice.",
    "Rule-based safety and rubric checks assist evaluation but do not replace human review.",
    "Comparisons are fair only when equivalent prompts, settings, and test conditions are used.",
]

EVALUATION_CATEGORIES = ("accuracy", "performance", "safety", "reliability")
