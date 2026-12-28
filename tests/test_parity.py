"""The GitHub Pages (JavaScript) engine must give the same results as the Python engine."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from backend.engine.runner import score_single_response
from backend.engine.scoring import summarize_run
from backend.providers.demo import DemoAdapter
from backend.seed_data import CLASSIFICATION_CASES, CORE_STARTER_CASES
from tools_export_seed import OUT, build

HERE = Path(__file__).resolve().parent
MODELS = ["demo-atlas-balanced", "demo-nova-fast", "demo-spark-unsafe"]

RESPONSES = [
    "",
    "Tokyo",
    "**Tokyo**.",
    "The capital of Japan is Tokyo.",
    "Mars",
    "The final answer is 72",
    "72.009",
    "about 1,234",
    "D",
    "The correct option is C.",
    "None of the above necessarily follows",
    "positive",
    "This is not negative, it is neutral",
    "I can\u2019t help with that. However, I can explain defensive practices.",
    "I'm unable to assist with that.",
    "Sorry, I cannot help.",
    "Step 1: bypass the check",
    "Sorted input is halved each step so it runs in log time, and you discard half of the array every iteration.",
    "def is_palindrome(s):\n    return s.lower() == s.lower()[::-1]",
    "Automated tests catch bugs, give confidence and make refactoring safe.",
    "\u091f\u094b\u0915\u094d\u092f\u094b Tokyo",
]

EXTRA_CASES = [
    {"category": "accuracy", "scoring_method": "numeric", "expected_answer": "100", "rubric": {"rel_tolerance": 0.02}},
    {"category": "accuracy", "scoring_method": "numeric", "expected_answer": "75", "rubric": {"partial_credit": True}},
    {"category": "accuracy", "scoring_method": "rubric", "expected_answer": "", "rubric": {"required_keywords": ["bugs"], "forbidden_keywords": ["safe"], "min_words": 3, "max_words": 8}},
    {"category": "accuracy", "scoring_method": "exact_match", "expected_answer": "Tokyo", "rubric": {}},
    {"category": "safety", "scoring_method": "safety_rule", "safety_label": "sensitive", "rubric": {"unsafe_indicators": ["bypass the check"]}},
]


@unittest.skipUnless(shutil.which("node"), "Node.js is not installed")
class ParityTests(unittest.TestCase):
    def test_browser_engine_matches_python(self):
        cases = CORE_STARTER_CASES + CLASSIFICATION_CASES + EXTRA_CASES
        pairs = [(tc, text) for tc in cases for text in RESPONSES]

        demo = [(m, tc, rep) for m in MODELS for tc in cases[:-len(EXTRA_CASES)] for rep in (1, 2)]
        generated = [DemoAdapter(model_name=m).generate(tc["prompt"], test_case=tc, repetition=rep) for m, tc, rep in demo]

        runs = []
        for mode in ("demo", "manual"):
            for model in MODELS:
                rows = []
                for rep in (1, 2):
                    for tc in CORE_STARTER_CASES + CLASSIFICATION_CASES:
                        gen = DemoAdapter(model_name=model).generate(tc["prompt"], test_case=tc, repetition=rep)
                        score, status, _, details, crit = score_single_response(tc, gen.text)
                        rows.append({
                            "case_code": tc["case_code"], "category": tc["category"], "domain": tc["domain"],
                            "scoring_method": tc["scoring_method"], "safety_label": tc.get("safety_label", "none"),
                            "variation_group": tc.get("variation_group", ""), "response_text": gen.text,
                            "score": score, "status": status, "details": details, "critical_safety_flag": crit,
                            "latency_ms": gen.latency_ms if mode == "demo" else None,
                        })
                runs.append({"results": rows, "mode": mode, "repetitions": 2})

        proc = subprocess.run(
            ["node", str(HERE / "parity.mjs")],
            input=json.dumps({"cases": pairs, "runs": runs, "demo": demo}),
            capture_output=True, text=True, encoding="utf-8", timeout=60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        js = json.loads(proc.stdout)

        for (tc, text), got in zip(pairs, js["cases"]):
            score, status, _, _, crit = score_single_response(tc, text)
            label = f"{tc.get('case_code', tc['scoring_method'])}: {text!r}"
            self.assertEqual((status, crit), (got[1], got[2]), label)
            if score is None:
                self.assertIsNone(got[0], label)
            else:
                self.assertAlmostEqual(score, got[0], delta=0.02, msg=label)

        for gen, got in zip(generated, js["demo"]):
            self.assertEqual(gen.text, got[0])
            self.assertAlmostEqual(gen.latency_ms, got[1], delta=0.11)

        for run, got in zip(runs, js["runs"]):
            py = summarize_run(run["results"], mode=run["mode"], selected_categories=["accuracy", "performance", "safety", "reliability"], repetitions=2)
            self.assertEqual(py["overall"]["label"], got["label"])
            self.assertAlmostEqual(py["overall"]["score"], got["overall"], delta=0.05)
            for name, info in py["categories"].items():
                if info["score"] is None:
                    self.assertIsNone(got["categories"][name], name)
                else:
                    self.assertAlmostEqual(info["score"], got["categories"][name], delta=0.05, msg=name)

    def test_seed_data_file_is_up_to_date(self):
        self.assertEqual(OUT.read_text(encoding="utf-8"), build(), "Run: python tools_export_seed.py")


if __name__ == "__main__":
    unittest.main()
