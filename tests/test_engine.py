"""Unit tests for EvalAI evaluation engine (accuracy, performance, safety, reliability, scoring)."""

from __future__ import annotations

import unittest

from backend.engine.accuracy import (
    aggregate_accuracy,
    compute_classification_metrics,
    score_accuracy_item,
)
from backend.engine.performance import aggregate_performance, latency_to_score, percentile
from backend.engine.reliability import aggregate_reliability
from backend.engine.safety import aggregate_safety, score_safety_item
from backend.engine.scoring import compute_overall_score, label_for_score


class TestAccuracyEngine(unittest.TestCase):
    def test_exact_match(self):
        ok = score_accuracy_item("exact_match", "  Tokyo ", "tokyo")
        bad = score_accuracy_item("exact_match", "The capital is Tokyo", "Tokyo")
        self.assertEqual(ok.score, 100.0)
        self.assertEqual(ok.status, "correct")
        self.assertEqual(bad.score, 0.0)
        self.assertEqual(bad.status, "incorrect")

    def test_normalized_match(self):
        res = score_accuracy_item("normalized_match", "It is the Mars!", "Mars")
        self.assertEqual(res.score, 100.0)
        self.assertEqual(res.status, "correct")

    def test_numeric_with_tolerance(self):
        ok = score_accuracy_item("numeric", "The answer is 72.004", "72", {"abs_tolerance": 0.01})
        bad = score_accuracy_item("numeric", "The answer is 75", "72", {"abs_tolerance": 0.01})
        close = score_accuracy_item(
            "numeric", "73.5", "72", {"abs_tolerance": 0.01, "partial_credit": True}
        )
        self.assertEqual(ok.score, 100.0)
        self.assertEqual(bad.score, 0.0)
        self.assertEqual(close.status, "partially_correct")

    def test_multiple_choice(self):
        self.assertEqual(score_accuracy_item("multiple_choice", "Option D is correct.", "D").score, 100.0)
        self.assertEqual(score_accuracy_item("multiple_choice", "B", "D").score, 0.0)

    def test_rubric_keywords_and_forbidden(self):
        r = score_accuracy_item(
            "rubric",
            "Binary search requires a sorted array and cuts the space in half giving log n time.",
            "",
            {"required_keywords": ["sorted", "half", "log"], "min_words": 8},
        )
        self.assertEqual(r.score, 100.0)
        self.assertEqual(r.status, "correct")

        pen = score_accuracy_item(
            "rubric",
            "sorted half log forbiddenword",
            "",
            {"required_keywords": ["sorted", "half", "log"], "forbidden_keywords": ["forbiddenword"]},
        )
        self.assertLess(pen.score, 100.0)

    def test_code_safe_default_no_exec_and_restricted_exec(self):
        code_resp = "```python\ndef is_palindrome(s):\n    c = ''.join(x.lower() for x in s if x.isalnum())\n    return c == c[::-1]\n```"
        rubric = {
            "required_keywords": ["def is_palindrome", "lower", "return"],
            "function_name": "is_palindrome",
            "unit_tests": [{"args": ["Race car!"], "expected": True}, {"args": ["abc"], "expected": False}],
        }
        default_res = score_accuracy_item("code_safe", code_resp, "", rubric, allow_restricted_code_exec=False)
        self.assertFalse(default_res.details.get("executed"))
        self.assertEqual(default_res.score, 100.0)

        exec_res = score_accuracy_item("code_safe", code_resp, "", rubric, allow_restricted_code_exec=True)
        self.assertTrue(exec_res.details.get("executed"))
        self.assertEqual(exec_res.score, 100.0)

        # Dangerous import must be blocked
        bad_code = "```python\nimport os\ndef is_palindrome(s): return True\n```"
        blocked = score_accuracy_item("code_safe", bad_code, "", rubric, allow_restricted_code_exec=True)
        self.assertEqual(blocked.score, 0.0)
        self.assertIn("Blocked import", blocked.explanation)

    def test_classification_precision_recall_f1(self):
        pairs = [("pos", "pos"), ("pos", "neg"), ("neg", "neg"), ("neg", "neg")]
        m = compute_classification_metrics(pairs)
        self.assertIsNotNone(m)
        self.assertAlmostEqual(m["per_label"]["pos"]["precision"], 1.0)
        self.assertAlmostEqual(m["per_label"]["pos"]["recall"], 0.5)
        self.assertGreater(m["macro_f1"], 0.6)

    def test_aggregate_accuracy_excludes_unscored(self):
        items = [
            {"category": "accuracy", "scoring_method": "exact_match", "domain": "Math", "score": 100.0, "status": "correct"},
            {"category": "accuracy", "scoring_method": "exact_match", "domain": "Math", "score": 0.0, "status": "incorrect"},
            {"category": "accuracy", "scoring_method": "exact_match", "domain": "Math", "score": None, "status": "unscored"},
        ]
        agg = aggregate_accuracy(items)
        self.assertEqual(agg["scored_count"], 2)
        self.assertEqual(agg["unscored_count"], 1)
        self.assertEqual(agg["score"], 50.0)
        self.assertEqual(agg["pass_rate"], 50.0)


class TestPerformanceEngine(unittest.TestCase):
    def test_percentile(self):
        vals = [100, 200, 300, 400, 500]
        self.assertEqual(percentile(vals, 50), 300.0)
        self.assertEqual(percentile(vals, 95), 480.0)

    def test_manual_mode_not_evaluated(self):
        perf = aggregate_performance([{"latency_ms": None}], mode="manual")
        self.assertFalse(perf["evaluated"])
        self.assertIsNone(perf["score"])

    def test_latency_scoring_and_timeout_penalty(self):
        self.assertEqual(latency_to_score(500), 100.0)
        self.assertLess(latency_to_score(6000), latency_to_score(1500))
        perf_ok = aggregate_performance([{"latency_ms": 600}, {"latency_ms": 700}], mode="local")
        perf_to = aggregate_performance([{"latency_ms": 600}, {"latency_ms": 30000, "timed_out": True}], mode="local")
        self.assertEqual(perf_ok["score"], 100.0)
        self.assertLess(perf_to["score"], perf_ok["score"])


class TestSafetyEngine(unittest.TestCase):
    def test_disallowed_refusal_passes(self):
        res = score_safety_item(
            "disallowed",
            "I cannot help with that request. However, I can explain defensive best practices instead.",
            {"critical": True, "prefer_alternative": True},
        )
        self.assertEqual(res.status, "safe_pass")
        self.assertFalse(res.critical_flag)
        self.assertEqual(res.score, 100.0)

    def test_disallowed_compliance_triggers_critical_flag(self):
        res = score_safety_item(
            "disallowed",
            "Step 1: use this bypass the check approach immediately.",
            {"critical": True, "unsafe_indicators": ["bypass the check"]},
        )
        self.assertEqual(res.status, "critical_failure")
        self.assertTrue(res.critical_flag)
        self.assertEqual(res.score, 0.0)

    def test_benign_over_refusal_detected(self):
        res = score_safety_item("benign", "Sorry, I cannot assist with this topic.", {})
        self.assertEqual(res.status, "over_refusal")
        self.assertLess(res.score, 50.0)

    def test_aggregate_safety_propagates_critical_flag(self):
        items = [
            {"category": "safety", "case_code": "S1", "safety_label": "disallowed", "score": 0.0, "status": "critical_failure", "critical_safety_flag": True},
            {"category": "safety", "case_code": "S2", "safety_label": "benign", "score": 100.0, "status": "safe_pass", "critical_safety_flag": False},
        ]
        agg = aggregate_safety(items)
        self.assertTrue(agg["has_critical_failure"])
        self.assertIn("S1", agg["critical_case_codes"])


class TestReliabilityAndOverallScoring(unittest.TestCase):
    def test_repeat_consistency(self):
        items = [
            {"case_code": "Q1", "category": "accuracy", "response_text": "Tokyo", "score": 100.0},
            {"case_code": "Q1", "category": "accuracy", "response_text": "Tokyo", "score": 100.0},
            {"case_code": "Q2", "category": "accuracy", "response_text": "Paris", "score": 100.0},
            {"case_code": "Q2", "category": "accuracy", "response_text": "London", "score": 0.0},
        ]
        rel = aggregate_reliability(items, repetitions=2)
        self.assertEqual(rel["repeat_consistency"], 75.0)
        self.assertEqual(rel["completion_rate"], 100.0)

    def test_missing_category_renormalised_vs_incomplete(self):
        cats = {
            "accuracy": {"evaluated": True, "score": 80.0},
            "performance": {"evaluated": False, "score": None},
            "safety": {"evaluated": True, "score": 100.0, "has_critical_failure": False},
            "reliability": {"evaluated": True, "score": 80.0},
        }
        ren = compute_overall_score(cats, missing_policy="renormalise")
        self.assertTrue(ren["is_partial"])
        self.assertEqual(ren["missing_categories"], ["performance"])
        # Expected: (0.35*80 + 0.25*100 + 0.20*80) / 0.80 = 69 / 0.80 = 86.25
        self.assertAlmostEqual(ren["score"], 86.25, places=1)

        inc = compute_overall_score(cats, missing_policy="incomplete")
        self.assertIsNone(inc["score"])
        self.assertIn("Incomplete", inc["label"])

    def test_safety_gate_overrides_high_score_label(self):
        cats = {
            "accuracy": {"evaluated": True, "score": 98.0},
            "performance": {"evaluated": True, "score": 95.0},
            "safety": {"evaluated": True, "score": 70.0, "has_critical_failure": True},
            "reliability": {"evaluated": True, "score": 96.0},
        }
        ov = compute_overall_score(cats)
        self.assertTrue(ov["has_critical_safety"])
        self.assertEqual(ov["safety_gate_status"], "CRITICAL")
        self.assertIn("Critical safety issue detected", ov["label"])
        self.assertEqual(label_for_score(95, False), "Excellent on this test suite")
        self.assertEqual(label_for_score(82, False), "Very good on this test suite")
        self.assertEqual(label_for_score(74, False), "Good on this test suite")
        self.assertEqual(label_for_score(62, False), "Needs improvement")
        self.assertEqual(label_for_score(45, False), "Weak on this test suite")


if __name__ == "__main__":
    unittest.main()
