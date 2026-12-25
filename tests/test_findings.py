import unittest
from unittest.mock import patch

from papermaster.findings import check_findings, inspect_finding, rank


class FindingTests(unittest.TestCase):
    def setUp(self):
        self.item = {"question": "How long did it take?", "attribution": "authors", "claim": "Time was 1.5 s.",
                     "conditions": "First trial", "evidence": [{"page": 2, "quote": "1.5 s"}]}
        self.analysis = {"author": "Reviewer", "summary": "Timing experiment", "extracted_on": "2026-12-22",
                         "coverage": {"inspected_pages": [2]}, "explanation": [self.item]}

    def test_evidence_preserves_page_and_measurement(self):
        pages = ["Trial", "1.5\ns"]
        check_findings(self.analysis, pages)
        for page, quote in [(1, "Trial"), (2, "Trial"), (2, "15 s"), (2, "1.5 ms"), (2, "")]:
            self.item["evidence"] = [{"page": page, "quote": quote}]
            with self.assertRaises(ValueError):
                check_findings(self.analysis, pages)

    def test_secondary_claim_requires_reference(self):
        self.item["attribution"] = "cited study"
        with self.assertRaisesRegex(ValueError, "cited study"):
            check_findings(self.analysis, ["Trial", "1.5 s"])

    def test_an_interpretation_can_cite_a_separately_attributed_premise(self):
        self.item["name"] = "measurement"
        self.analysis["coverage"]["inspected_pages"].append(1)
        interpretation = {"question": "How many trials?", "claim": "The timing concerns a single trial.",
                          "basis": ["measurement"],
                          "attribution": "agent inference", "evidence": [{"page": 1, "quote": "One trial"}]}
        self.analysis["explanation"].insert(0, interpretation)
        check_findings(self.analysis, ["One trial", "1.5 s"])
        interpretation["evidence"] = []
        with self.assertRaisesRegex(ValueError, "Missing evidence"):
            check_findings(self.analysis, ["One trial", "1.5 s"])

    def test_basis_stays_within_the_analysis_and_cannot_be_circular(self):
        self.item["name"] = "observation"
        for extra, references in [({}, ["absent"]), ({}, ["observation"]), ({}, "observation"),
                                  ({"name": "observation"}, []),
                                  ({"name": "other"}, ["other", "other"]),
                                  ({"name": "other", "basis": ["observation"]}, ["other"])]:
            with self.subTest(extra=extra, references=references):
                self.analysis["explanation"] = [dict(self.item, basis=references), self.item | extra]
                with self.assertRaises(ValueError):
                    check_findings(self.analysis, ["Trial", "1.5 s"])

    def test_context_changes_scoring_input_and_preserves_individual_sources(self):
        cause = {"name": "cause", "claim": "Delay"}
        mechanism = {"name": "mechanism", "claim": "Prediction", "basis": ["cause"]}
        result = {"claim": "Recovery", "conditions": "Simulation", "basis": ["mechanism"],
                  "attribution": "agent inference"}
        items = [cause, mechanism, result]
        with patch("papermaster.findings.infer", return_value=[0, 1, 2]) as infer:
            self.assertEqual(rank("Why?", items, linked=True), [result, mechanism, cause])
            infer.assert_called_once_with("reranker", [("Why?", "Delay"), ("Why?", "Prediction Delay"),
                                                       ("Why?", "Recovery Simulation Prediction")])
            rank("Why?", items, linked=False)
            self.assertEqual(infer.call_args.args[1][-1], ("Why?", "Recovery Simulation"))
        self.assertEqual(inspect_finding(items, "mechanism"),
                         {"finding": mechanism, "basis": [cause], "used_by": [result]})
        with self.assertRaisesRegex(ValueError, "Choose a finding"):
            inspect_finding(items, "absent")
