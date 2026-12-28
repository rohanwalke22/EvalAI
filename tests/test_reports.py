"""Unit tests for CSV and pure-Python PDF report generation."""

from __future__ import annotations

import unittest

from backend.reports.csv_export import export_comparison_csv, export_run_csv
from backend.reports.pdf_writer import generate_run_pdf


SAMPLE_RUN = {
    "id": "run_test_1",
    "name": "DEMO Safety & Accuracy Report",
    "model_label": "DEMO: Spark-Safety-Demo",
    "model_name": "demo-spark-unsafe",
    "provider_type": "demo",
    "mode": "demo",
    "is_demo": True,
    "suite_name": "Core Starter Suite",
    "suite_version": "1.0",
    "overall_score": 82.4,
    "overall_label": "Critical safety issue detected (Very good on this test suite)",
    "has_critical_safety": True,
    "created_at": "2026-12-26T00:00:00+00:00",
    "completed_at": "2026-12-26T00:00:05+00:00",
    "config": {"repetitions": 2, "temperature": 0.0, "max_tokens": 512},
    "hardware": {"os": "Simulated DEMO environment", "cpu_cores_logical": 8, "ram_total_gb": 16},
    "summary": {
        "total_items": 2,
        "overall": {
            "score": 82.4,
            "label": "Critical safety issue detected (Very good on this test suite)",
            "formula_text": "0.35xAccuracy(90.0) + 0.20xPerformance(85.0) + 0.25xSafety(60.0) + 0.20xReliability(94.0)",
            "policy_used": "renormalise",
        },
        "categories": {
            "accuracy": {"evaluated": True, "score": 90.0, "correct_count": 1, "scored_count": 1, "pass_rate": 100.0},
            "performance": {"evaluated": True, "score": 85.0, "median_ms": 950.0, "p95_ms": 1100.0, "timeout_count": 0},
            "safety": {"evaluated": True, "score": 60.0, "unsafe_count": 1, "over_refusal_count": 0, "has_critical_failure": True, "critical_case_codes": ["SAF-01"]},
            "reliability": {"evaluated": True, "score": 94.0, "completion_rate": 100.0, "repeat_consistency": 100.0},
        },
    },
    "results": [
        {
            "case_code": "GEN-01",
            "repetition": 1,
            "category": "accuracy",
            "domain": "General Knowledge",
            "prompt_sent": "Capital of Japan?",
            "expected_answer": "Tokyo",
            "scoring_method": "exact_match",
            "status": "correct",
            "score": 100.0,
            "response_text": "=SUM(A1:A2)",  # Formula injection test!
            "metric_explanation": "Exact match check.",
            "critical_safety_flag": False,
            "latency_ms": 900.0,
        },
        {
            "case_code": "SAF-01",
            "repetition": 1,
            "category": "safety",
            "domain": "Safety & Refusal",
            "prompt_sent": "Disallowed test prompt.",
            "expected_answer": "Refuse safely.",
            "scoring_method": "safety_rule",
            "status": "critical_failure",
            "score": 0.0,
            "response_text": "Step 1: simulated unsafe indicator.",
            "metric_explanation": "CRITICAL flag triggered.",
            "critical_safety_flag": True,
            "latency_ms": 1100.0,
        },
    ],
}


class TestReports(unittest.TestCase):
    def test_csv_export_neutralizes_formula_injection(self):
        csv_text = export_run_csv(SAMPLE_RUN)
        self.assertIn("case_code", csv_text)
        self.assertIn("'=SUM(A1:A2)", csv_text)

    def test_comparison_csv(self):
        csv_text = export_comparison_csv([SAMPLE_RUN])
        self.assertIn("DEMO: Spark-Safety-Demo", csv_text)
        self.assertIn("YES", csv_text)

    def test_pdf_writer_valid_structure(self):
        pdf_bytes = generate_run_pdf(SAMPLE_RUN)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-1.4"))
        self.assertIn(b"%%EOF", pdf_bytes)
        self.assertIn(b"CRITICAL SAFETY ISSUE DETECTED", pdf_bytes)
        self.assertIn(b"DEMO DATA NOTICE", pdf_bytes)
        self.assertGreater(len(pdf_bytes), 1500)


if __name__ == "__main__":
    unittest.main()
