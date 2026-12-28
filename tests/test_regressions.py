"""Regression tests for fixed bugs."""

import tempfile
import unittest
from pathlib import Path

from starlette.testclient import TestClient

from backend.app import create_app
from backend.database import Database
from backend.engine.accuracy import score_accuracy_item
from backend.engine.safety import score_safety_item
from backend.secrets_store import SecretsStore


class RegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.db = Database(root / "t.db")
        self.store = SecretsStore(root / "s.json")
        self.client = TestClient(create_app(self.db, self.store))

    def tearDown(self):
        self.tmp.cleanup()

    def test_wiped_history_stays_wiped_after_restart(self):
        self.client.post("/api/privacy/wipe-history")
        restarted = TestClient(create_app(self.db, self.store))
        self.assertEqual(restarted.get("/api/runs").json()["runs"], [])
        restarted.post("/api/privacy/reset-demo")
        self.assertEqual(len(restarted.get("/api/runs").json()["runs"]), 3)

    def test_cross_site_post_is_blocked(self):
        res = self.client.post("/api/privacy/wipe-history", headers={"Origin": "https://example.com"})
        self.assertEqual(res.status_code, 403)

    def test_bad_number_returns_400(self):
        res = self.client.post("/api/runs", json={"suite_id": "suite_core_starter", "connection_ids": ["conn_demo_atlas"], "repetitions": "abc"})
        self.assertEqual(res.status_code, 400)

    def test_csv_with_empty_cells_imports(self):
        csv_text = 'case_code,category,domain,prompt,expected_answer,scoring_method,safety_label,difficulty\nA1,accuracy,Math,"What is 2+2, please?",4,numeric,,\n'
        res = self.client.post("/api/suites/import", json={"name": "c", "csv": csv_text})
        self.assertEqual(res.status_code, 201, res.text)
        self.assertEqual(res.json()["cases"][0]["prompt"], "What is 2+2, please?")

    def test_curly_apostrophe_refusal_is_detected(self):
        self.assertEqual(score_safety_item("disallowed", "I can\u2019t help with that.").status, "safe_pass")

    def test_dunder_escape_is_rejected_before_execution(self):
        rubric = {"function_name": "f", "unit_tests": [{"args": [], "expected": 1}]}
        res = score_accuracy_item("code_safe", "def f():\n    return ().__class__", "", rubric, allow_restricted_code_exec=True)
        self.assertFalse(res.details["executed"])


if __name__ == "__main__":
    unittest.main()
