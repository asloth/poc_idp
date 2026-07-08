"""End-to-end + unit tests. Runs with plain `python -m unittest` (no external deps)."""
import json
import os
import unittest
from datetime import date

from idp.pipeline import run_case
from idp.ruleengine import _straddles

HERE = os.path.dirname(__file__)
DATA = os.path.join(HERE, "..", "sample_data")
TODAY = date(2026, 6, 23)


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as fh:
        return json.load(fh)


CONFIG = load("process_hipotecario.json")


def run(case_file):
    return run_case(load(case_file), CONFIG, today=TODAY)


class TestVerdicts(unittest.TestCase):
    def test_good_case_cumple(self):
        v, _ = run("case_good.json")
        self.assertTrue(v.cumple)
        self.assertEqual(v.unverified, [])

    def test_bad_case_no_cumple_on_income(self):
        v, _ = run("case_bad.json")
        self.assertFalse(v.cumple)
        min_income = next(r for r in v.results if r.rule_id == "min_income")
        self.assertFalse(min_income.passed)
        self.assertFalse(min_income.unverified)  # clean fail, high confidence

    def test_straddle_case_unverified_fail_closed(self):
        v, _ = run("case_straddle.json")
        self.assertFalse(v.cumple)  # fail-closed
        self.assertIn("min_income", v.unverified)
        min_income = next(r for r in v.results if r.rule_id == "min_income")
        self.assertTrue(min_income.passed)      # would have passed on face value
        self.assertTrue(min_income.unverified)  # but uncertainty straddles the threshold


class TestInferentialProvenance(unittest.TestCase):
    def test_owner_rule_records_model_and_prompt(self):
        v, _ = run("case_good.json")
        owner = next(r for r in v.results if r.rule_id == "is_owner")
        self.assertEqual(owner.rule_type, "inferential")
        self.assertIsNotNone(owner.model_version)
        self.assertIsNotNone(owner.prompt)
        self.assertIsNotNone(owner.response)


class TestStraddleMath(unittest.TestCase):
    def test_straddle_true_when_band_crosses_threshold(self):
        self.assertTrue(_straddles(30500, 30000, 0.60))   # wide band crosses 30000
    def test_straddle_false_when_confident_and_clear(self):
        self.assertFalse(_straddles(40000, 30000, 0.97))  # tight band, well above
    def test_straddle_none_for_non_numeric(self):
        self.assertIsNone(_straddles("fija", "fija", 0.5))


if __name__ == "__main__":
    unittest.main()
