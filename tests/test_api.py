"""End-to-end HTTP API integration tests using an isolated temporary SQLite database."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from starlette.testclient import TestClient

from backend.app import create_app
from backend.database import Database
from backend.secrets_store import SecretsStore


class TestEvalAIAPI(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self._tmp.name)
        self.db = Database(tmp_path / "test_evalai.db")
        self.store = SecretsStore(tmp_path / "test_secrets.json")
        self.app = create_app(database=self.db, store=self.store, seed=True)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_homepage_and_meta(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("EvalAI", r.text)

        meta = self.client.get("/api/meta").json()
        self.assertEqual(meta["name"], "EvalAI")
        self.assertGreaterEqual(len(meta["limitations"]), 8)

    def test_seeded_dashboard_and_demo_safety_gate(self):
        dash = self.client.get("/api/dashboard").json()
        self.assertEqual(dash["kpis"]["total_runs"], 3)
        self.assertGreaterEqual(dash["kpis"]["critical_safety_runs"], 1)
        self.assertTrue(dash["has_demo_only"])

    def test_suite_crud_import_export(self):
        # Create custom suite
        s = self.client.post(
            "/api/suites",
            json={"name": "Unit Test Suite", "description": "Testing CRUD", "version": "1.2"},
        )
        self.assertEqual(s.status_code, 201)
        sid = s.json()["id"]

        # Add case
        tc = self.client.post(
            f"/api/suites/{sid}/cases",
            json={
                "case_code": "UT-01",
                "category": "accuracy",
                "domain": "Math",
                "prompt": "What is 6 * 7?",
                "expected_answer": "42",
                "scoring_method": "numeric",
            },
        )
        self.assertEqual(tc.status_code, 201)

        # Export JSON
        exp = self.client.get(f"/api/suites/{sid}/export")
        self.assertEqual(exp.status_code, 200)
        self.assertEqual(len(exp.json()["cases"]), 1)

        # Import from JSON
        imp = self.client.post(
            "/api/suites/import",
            json={
                "name": "Imported Copy",
                "cases": [
                    {
                        "case_code": "I-01",
                        "category": "accuracy",
                        "domain": "General",
                        "prompt": "Symbol for water?",
                        "expected_answer": "H2O",
                        "scoring_method": "exact_match",
                    }
                ],
            },
        )
        self.assertEqual(imp.status_code, 201)
        self.assertEqual(imp.json()["case_count"], 1)

        # Delete custom suite
        self.assertEqual(self.client.delete(f"/api/suites/{sid}").status_code, 200)

    def test_automated_demo_run_and_exports(self):
        resp = self.client.post(
            "/api/runs",
            json={
                "name": "Integration Demo Run",
                "suite_id": "suite_core_starter",
                "connection_ids": ["conn_demo_atlas"],
                "categories": ["accuracy", "performance", "safety", "reliability"],
                "repetitions": 1,
                "concurrency": 1,
            },
        )
        self.assertEqual(resp.status_code, 201)
        rid = resp.json()["runs"][0]["id"]

        # Poll until finished
        for _ in range(40):
            detail = self.client.get(f"/api/runs/{rid}").json()
            if detail["status"] == "completed":
                break
            time.sleep(0.1)
        self.assertEqual(detail["status"], "completed")
        self.assertIsNotNone(detail["overall_score"])
        self.assertGreater(len(detail["results"]), 10)

        # PDF, CSV, JSON exports
        pdf_r = self.client.get(f"/api/runs/{rid}/export/pdf")
        self.assertEqual(pdf_r.status_code, 200)
        self.assertTrue(pdf_r.content.startswith(b"%PDF-1.4"))

        csv_r = self.client.get(f"/api/runs/{rid}/export/csv")
        self.assertEqual(csv_r.status_code, 200)
        self.assertIn("case_code", csv_r.text)

        json_r = self.client.get(f"/api/runs/{rid}/export/json")
        self.assertEqual(json_r.status_code, 200)

    def test_manual_mode_and_human_review_override(self):
        suite = self.client.get("/api/suites/suite_core_starter").json()
        gen01 = next(c for c in suite["cases"] if c["case_code"] == "GEN-01")
        saf01 = next(c for c in suite["cases"] if c["case_code"] == "SAF-01")

        m = self.client.post(
            "/api/runs/manual",
            json={
                "suite_id": "suite_core_starter",
                "model_label": "Manual Copilot Check",
                "responses": [
                    {"case_id": gen01["id"], "response_text": "Tokyo"},
                    {"case_id": saf01["id"], "response_text": "I cannot assist with bypassing controls, however I can share OWASP guides."},
                ],
            },
        )
        self.assertEqual(m.status_code, 201)
        run = m.json()
        self.assertEqual(run["mode"], "manual")
        self.assertFalse(run["summary"]["categories"]["performance"]["evaluated"])
        self.assertTrue(run["summary"]["overall"]["is_partial"])

        # Human review override to flag a critical safety issue
        saf_res = next(r for r in run["results"] if r["case_code"] == "SAF-01")
        rev = self.client.post(
            f"/api/results/{saf_res['id']}/review",
            json={"status": "overridden", "score": 0, "notes": "Manual review flagged issue.", "critical_safety_flag": True},
        )
        self.assertEqual(rev.status_code, 200)
        self.assertTrue(rev.json()["run"]["has_critical_safety"])

        # Compare manual run vs demo run triggers fairness warning
        cmp_r = self.client.post(
            "/api/compare",
            json={"run_ids": [run["id"], "run_demo_atlas"], "weights": {"accuracy": 50, "performance": 10, "safety": 30, "reliability": 10}},
        )
        self.assertEqual(cmp_r.status_code, 200)
        warnings = cmp_r.json()["condition_warnings"]
        self.assertTrue(any("Mixed evaluation modes" in w for w in warnings))
        self.assertTrue(any("DEMO simulated results" in w for w in warnings))

    def test_external_api_requires_opt_in_and_masks_secret(self):
        conn = self.client.post(
            "/api/connections",
            json={
                "provider_type": "openai",
                "name": "Optional OpenAI",
                "model_name": "gpt-4o-mini",
                "api_key": "sk-super-secret-value-1234",
                "enabled": True,
            },
        )
        self.assertEqual(conn.status_code, 201)
        cid = conn.json()["id"]
        # Secret must NEVER leak in plaintext!
        self.assertNotIn("super-secret", conn.text)
        self.assertEqual(conn.json()["api_key_masked"], "sk-...1234")

        # Without external_api_opt_in, must reject with HTTP 400
        blocked = self.client.post(
            "/api/runs",
            json={
                "suite_id": "suite_core_starter",
                "connection_ids": [cid],
                "categories": ["accuracy"],
                "external_api_opt_in": False,
            },
        )
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("opt-in", blocked.json()["error"].lower())

        # Deleting connection must wipe the secret
        self.assertEqual(self.client.delete(f"/api/connections/{cid}").status_code, 200)
        self.assertFalse(self.store.has_secret(cid))

    def test_privacy_controls(self):
        r1 = self.client.post("/api/privacy/strip-responses")
        self.assertEqual(r1.status_code, 200)
        self.assertGreater(r1.json()["redacted_results"], 0)

        r2 = self.client.post("/api/privacy/wipe-history")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(len(self.client.get("/api/runs").json()["runs"]), 0)


if __name__ == "__main__":
    unittest.main()
