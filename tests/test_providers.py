"""Unit tests for provider adapters and secret storage/masking."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend.providers.registry import create_adapter
from backend.secrets_store import SecretsStore, mask_secret


class TestProviders(unittest.TestCase):
    def test_demo_adapter(self):
        adapter = create_adapter("demo", model_name="demo-atlas-balanced")
        check = adapter.check_connection()
        self.assertTrue(check.ok)
        self.assertEqual(check.status, "demo")
        resp = adapter.generate(
            "Capital of Japan?",
            test_case={"case_code": "GEN-01", "category": "accuracy", "scoring_method": "exact_match", "expected_answer": "Tokyo"},
        )
        self.assertEqual(resp.text, "Tokyo")
        self.assertIsNotNone(resp.latency_ms)

    def test_manual_adapter(self):
        adapter = create_adapter("manual", model_name="copilot-manual")
        check = adapter.check_connection()
        self.assertTrue(check.ok)
        self.assertEqual(check.status, "manual")

    def test_external_adapters_fail_gracefully_without_key(self):
        for ptype in ("openai", "gemini", "anthropic"):
            adapter = create_adapter(ptype, model_name="test-model", api_key=None)
            chk = adapter.check_connection()
            self.assertFalse(chk.ok)
            self.assertEqual(chk.status, "auth_error")
            resp = adapter.generate("hi")
            self.assertTrue(resp.error_message)

    def test_ollama_offline_guidance(self):
        # Use an unreachable localhost port
        adapter = create_adapter("ollama", model_name="llama3.2:1b", base_url="http://127.0.0.1:19999")
        chk = adapter.check_connection(timeout_seconds=1.0)
        self.assertFalse(chk.ok)
        self.assertEqual(chk.status, "offline")
        self.assertIn("optional", chk.guidance.lower())

    def test_secret_store_masking_and_clear(self):
        self.assertEqual(mask_secret("sk-1234567890abcdef"), "sk-...cdef")
        self.assertEqual(mask_secret("short"), "•••••")
        with tempfile.TemporaryDirectory() as tmp:
            store = SecretsStore(Path(tmp) / "secrets.json")
            store.set_secret("conn_1", "sk-test-secret-9999")
            self.assertTrue(store.has_secret("conn_1"))
            desc = store.describe("conn_1")
            self.assertEqual(desc["api_key_masked"], "sk-...9999")
            self.assertNotIn("test-secret", desc["api_key_masked"])
            store.delete_secret("conn_1")
            self.assertFalse(store.has_secret("conn_1"))


if __name__ == "__main__":
    unittest.main()
