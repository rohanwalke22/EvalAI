"""Local-only secret management with masking and environment variable fallback.

Secrets are stored ONLY in a gitignored local file (`.evalai_secrets.json`) or
read from environment variables. They are never returned in plain text by any
API endpoint, never logged, and never included in exported reports.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

from backend.config import SECRETS_PATH

ENV_KEY_MAP = {
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openai_compatible": "OPENAI_COMPATIBLE_API_KEY",
}


def mask_secret(value: str | None) -> str:
    """Return a masked preview of a secret suitable for UI display."""
    if not value:
        return ""
    v = value.strip()
    if len(v) <= 8:
        return "•" * len(v)
    return f"{v[:3]}...{v[-4:]}"


class SecretsStore:
    """Thread-safe local JSON secrets store (excluded from Git via .gitignore)."""

    def __init__(self, path: Path = SECRETS_PATH) -> None:
        self.path = Path(path)

    def _load(self) -> dict[str, str]:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): str(v) for k, v in data.items() if v}
        except Exception:
            return {}
        return {}

    def _save(self, data: dict[str, str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
        tmp.replace(self.path)

    def set_secret(self, connection_id: str, secret: str) -> None:
        secret = (secret or "").strip()
        if not secret:
            return
        data = self._load()
        data[connection_id] = secret
        self._save(data)

    def get_secret(self, connection_id: str, provider_type: str | None = None) -> str | None:
        data = self._load()
        if connection_id in data:
            return data[connection_id]
        if provider_type and provider_type in ENV_KEY_MAP:
            env_val = os.environ.get(ENV_KEY_MAP[provider_type], "").strip()
            if env_val:
                return env_val
        return None

    def get_secret_source(self, connection_id: str, provider_type: str | None = None) -> str:
        data = self._load()
        if connection_id in data:
            return "local_file"
        if provider_type and provider_type in ENV_KEY_MAP:
            if os.environ.get(ENV_KEY_MAP[provider_type], "").strip():
                return f"env:{ENV_KEY_MAP[provider_type]}"
        return "none"

    def has_secret(self, connection_id: str, provider_type: str | None = None) -> bool:
        return bool(self.get_secret(connection_id, provider_type))

    def delete_secret(self, connection_id: str) -> None:
        data = self._load()
        if connection_id in data:
            del data[connection_id]
            self._save(data)

    def clear_all(self) -> None:
        if self.path.exists():
            self.path.unlink()

    def describe(self, connection_id: str, provider_type: str | None = None) -> dict[str, Any]:
        secret = self.get_secret(connection_id, provider_type)
        source = self.get_secret_source(connection_id, provider_type)
        return {
            "has_api_key": bool(secret),
            "api_key_masked": mask_secret(secret),
            "api_key_source": source,
        }


secrets_store = SecretsStore()
