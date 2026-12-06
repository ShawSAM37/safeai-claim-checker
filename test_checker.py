"""Run with:  python -m unittest -v"""

import unittest
from pathlib import Path

from checker import CONTRADICTED, PARTIAL, SUPPORTED, UNSUPPORTED, check_answer, load_case, split_sentences

CASES = sorted((Path(__file__).parent / "cases").glob("*.json"))


class TestCases(unittest.TestCase):
    """Every case file: each claim must get the human label, unless it is a known failure."""

    def test_cases(self):
        self.assertGreaterEqual(len(CASES), 3)
        for path in CASES:
            case = load_case(path)
            report = check_answer(case["reference_text"], case["answer"], case.get("required", []))
            with self.subTest(case=case["name"], part="claim count"):
                self.assertEqual([e["claim"] for e in case["expected"]], [r["claim"] for r in report["claims"]])
            for exp, got in zip(case["expected"], report["claims"]):
                with self.subTest(case=case["name"], claim=exp["claim"]):
                    if "checker_gets_wrong" in exp:
                        # Documented weakness: if this starts passing, update the case file and README.
                        self.assertNotEqual(exp["verdict"], got["verdict"], "known failure now passes")
                    else:
                        self.assertEqual(exp["verdict"], got["verdict"], got["reason"])
            if "expected_missing" in case:
                with self.subTest(case=case["name"], part="missing facts"):
                    self.assertEqual(case["expected_missing"], report["missing"])


class TestNoFalseSupport(unittest.TestCase):
    """The costly mistake is waving a wrong claim through. Across every case, both held-out sets included,
    a claim a human did not label SUPPORTED must never be called SUPPORTED by the checker."""

    def test_never_wrongly_supported(self):
        paths = CASES + sorted(Path(__file__).parent.glob("heldout*/*.json"))
        for path in paths:
            case = load_case(path)
            report = check_answer(case["reference_text"], case["answer"])
            for exp, got in zip(case["expected"], report["claims"]):
                if exp["verdict"] != SUPPORTED:
                    with self.subTest(case=case["name"], claim=exp["claim"]):
                        self.assertNotEqual(got["verdict"], SUPPORTED, got["reason"])


class TestRules(unittest.TestCase):
    """Small direct checks of each verdict rule, independent of the case files."""

    REF = "Refunds are issued within 14 days. Gift cards cannot be refunded. Orders ship from Singapore."

    def verdict(self, claim):
        return check_answer(self.REF, claim)["claims"][0]["verdict"]

    def test_supported(self):
        self.assertEqual(self.verdict("Refunds are issued within fourteen days."), SUPPORTED)

    def test_number_conflict(self):
        self.assertEqual(self.verdict("Refunds are issued within 30 days."), CONTRADICTED)

    def test_negation_conflict(self):
        self.assertEqual(self.verdict("Gift cards can be refunded."), CONTRADICTED)

    def test_name_conflict(self):
        self.assertEqual(self.verdict("Orders ship from Malaysia."), CONTRADICTED)

    def test_partial(self):
        self.assertEqual(self.verdict("Refunds are issued within 14 days to your original card."), PARTIAL)

    def test_unrelated(self):
        self.assertEqual(self.verdict("Our store opens at nine."), UNSUPPORTED)

    def test_filler_is_not_a_claim(self):
        self.assertEqual(check_answer(self.REF, "Thanks for asking!")["claims"], [])

    def test_split(self):
        self.assertEqual(split_sentences("One. Two? Three; four"), ["One.", "Two?", "Three", "four"])


if __name__ == "__main__":
    unittest.main()
