"""Scientific explanations and independent, source-grounded review."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from papermaster.batches import review_paper
from papermaster.findings import check_findings, findings, reading
from papermaster.library import Library
from tests.records import add_paper, result


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.library = Library(Path(temp.name) / "library")
        self.batch = Path(temp.name) / "batch"
        self.pages = ["Figure 1. Encode the incoming signal.", "Subtract the predicted drift.",
                      "Only steady motion was tested."]
        add_paper(self.library, {"id": "0001", "title": "Signal correction"}, self.pages)
        self.library.analysis_plan(output=self.batch)
        fingerprint = self.library.get("0001")["file_sha256"]
        self.analysis = result(fingerprint, self.pages[0], "Predict and remove drift from a changing signal.",
            coverage={"inspected_pages": [1, 2, 3], "gaps": ["Transient behavior remains unclear."]},
            explanation=[
                {"name": "flow", "question": "How does the correction stage use the encoder?",
                 "claim": "Encode the signal, then remove predicted drift.", "attribution": "authors",
                 "evidence": [{"page": 1, "locator": "Figure 1", "quote": self.pages[0]},
                              {"page": 2, "quote": self.pages[1]}]},
                {"name": "scope", "question": "Where does the validation stop?", "basis": ["test"],
                 "claim": "Generalization to transients is open.", "attribution": "agent inference",
                 "evidence": [{"page": 3, "quote": self.pages[2]}]}],
            support=[{"name": "test", "claim": "The test used steady motion.", "attribution": "authors",
                      "evidence": [{"page": 3, "quote": self.pages[2]}]}])
        self.review = {"pdf_sha256": fingerprint, "questions": [
            {"question": "How is the output constructed?", "expected": "Subtract an estimated nuisance term.",
             "evidence": [{"page": 2, "quote": self.pages[1]}]}]}

    def save(self, subfolder, data):
        (self.batch / subfolder / "0001.json").write_text(json.dumps(data), encoding="utf-8")

    def test_reading_order_is_independent_of_support_and_question_ranking(self):
        self.save("results", self.analysis | {"assessment": {"reviewer": "Unverified", "questions": ["Claimed"]}})
        report = self.library.import_analyses(self.batch, apply=True)
        self.assertEqual(report["unreviewed"], ["0001"])
        self.assertEqual(report["gaps"][0]["gaps"], self.analysis["coverage"]["gaps"])
        overview = findings(self.library, "0001")
        self.assertEqual([item["name"] for item in overview["explanation"]], ["flow", "scope"])
        self.assertEqual(overview["explanation"][0]["pages"], [1, 2])
        self.assertNotIn("evidence", overview["explanation"][0])
        self.assertIsNone(overview["assessment"])
        detail = findings(self.library, "0001", finding="flow")["finding"]
        self.assertEqual(detail["evidence"][0]["locator"], "Figure 1")
        self.assertEqual(self.library.search("encoder", scope="analysis")["total"], 1)
        with patch("papermaster.findings.models_available", return_value=True), \
                patch("papermaster.findings.infer", return_value=[0, 2, 1]) as infer:
            ranked = findings(self.library, "0001", "How does it work?")
            self.assertIn("encoder", infer.call_args.args[1][0][1])
            self.assertEqual(ranked["findings"][0]["name"], "scope")

    def test_question_returns_a_premise_outside_the_top_three_results(self):
        self.analysis["support"].append({"claim": "The first diagram shows an encoder.", "attribution": "authors",
                                         "evidence": [{"page": 1, "quote": self.pages[0]}]})
        self.library.save_analysis("0001", self.analysis, 1)
        with patch("papermaster.findings.models_available", return_value=True), \
                patch("papermaster.findings.infer", return_value=[2, 3, 0, 1]):
            ranked = findings(self.library, "0001", "What limits the claim?")
        self.assertEqual(len(ranked["findings"]), 3)
        self.assertEqual(ranked["basis"][0]["name"], "test")
        self.assertEqual(ranked["basis"][0]["pages"], [3])

    def test_explanation_contains_findings_and_support_is_optional(self):
        unnamed = result(self.analysis["pdf_sha256"], self.pages[0], "Signal encoding")
        del unnamed["explanation"][0]["name"]
        check_findings(unnamed, self.pages)
        for change in ({"explanation": []}, {"explanation": ["flow"]}, {"explanation": None},
                       {"explanation": self.analysis["support"]}, {"support": "test"},
                       {"support": [self.analysis["explanation"][0]]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_findings(self.analysis | change, self.pages)
        del self.analysis["explanation"]
        self.save("results", self.analysis)
        report = self.library.import_analyses(self.batch, apply=True)
        self.assertIn("explanation", report["errors"][0]["error"])
        self.assertEqual(self.library.get("0001")["revision"], 1)

    def test_old_findings_cannot_count_as_an_explanation_or_appear_in_search(self):
        content = result(self.analysis["pdf_sha256"], self.pages[0], "Obsolete observation")
        content["format"] = "scientific-findings-v1"
        content["details"] = content.pop("explanation")
        self.save("results", content)
        self.assertTrue(self.library.import_analyses(self.batch, apply=True)["errors"])
        with self.library.connect() as db:
            key = self.library._insert_analysis(db, "0001", content, "local", content["pdf_sha256"])
            db.execute("INSERT INTO analysis_fts VALUES ('0001', ?, 'obsolete')", (key,))
        self.assertEqual(self.library.analysis_plan()["pending"], 1)
        self.assertEqual(self.library.stats()["analyses"], 0)
        record = self.library.get("0001")
        self.assertEqual((record["analysis_count"], record["analyses"]), (0, []))
        self.assertEqual(self.library.search("obsolete", scope="analysis")["total"], 0)
        exported = self.library.export_bundle(["0001"], self.batch / "paper.papermaster")
        self.assertEqual(exported["analyses"], 0)
        with self.library.connect() as db:
            self.assertEqual(self.library._index(db, "0001"), 0)
        with self.assertRaisesRegex(ValueError, "No structured analysis"):
            findings(self.library, "0001")

    def test_opening_a_catalog_initializes_the_analysis_column_once(self):
        with self.library.connect() as db:
            db.execute("ALTER TABLE analyses DROP COLUMN format")
        library = Library(self.library.root)
        self.assertEqual(library.analysis_plan()["pending"], 1)
        library.save_analysis("0001", self.analysis, 1)
        self.assertEqual(Library(library.root, read_only=True).stats()["analyses"], 1)
        self.assertEqual(Library(library.root).analysis_plan()["pending"], 0)

    def test_theory_and_synthesis_follow_their_own_questions(self):
        for question, claim, attribution in [
            ("Where is compactness used?", "A subsequence converges.", "authors"),
            ("Why do the studies disagree?", "Their inclusion rules differ.", "author interpretation"),
        ]:
            with self.subTest(question=question):
                content = result("source", claim, claim)
                content["explanation"][0].update(question=question, attribution=attribution)
                check_findings(content, [claim])
                self.assertEqual(reading(content)["explanation"][0]["question"], question)

    def test_review_checks_source_outside_extraction_and_hides_the_answer_key(self):
        self.analysis["summary"] = "The experiment tests signal correction under steady motion."
        self.analysis["coverage"]["inspected_pages"] = [3]
        self.analysis["explanation"].pop(0)
        self.save("results", self.analysis)
        self.save("reviews", self.review)
        packet = review_paper(self.library, self.batch, "0001")
        self.assertEqual(packet["questions"], ["How is the output constructed?"])
        self.assertNotIn("nuisance", json.dumps(packet))
        self.assertNotIn("drift", json.dumps(packet))
        self.assertNotIn("quote", json.dumps(packet))
        self.assertEqual(packet["support"][0]["name"], "test")
        self.assertFalse(self.library.import_analyses(self.batch, apply=True)["imported"])
        self.review.update(review_id=packet["review_id"], reviewer="Reviewer")
        for verdict in ("missing", "partial", "contradicted"):
            self.review["questions"][0].update(answer="Unspecified", verdict=verdict, reason="Trace the output.")
            self.save("reviews", self.review)
            report = self.library.import_analyses(self.batch, apply=True)
            self.assertEqual(report["reviews"][0]["counts"], {verdict: 1})
            self.assertEqual(report["reviews"][0]["issues"][0]["pages"], [2])
            self.assertFalse(report["imported"])
        self.assertEqual(self.library.get("0001")["revision"], 1)
        self.review["questions"][0]["evidence"][0]["quote"] = "Invented reference."
        self.save("reviews", self.review)
        with self.assertRaisesRegex(ValueError, "quotation"):
            review_paper(self.library, self.batch, "0001")

    def test_judgments_are_bound_to_the_exact_analysis_and_source_questions(self):
        self.save("results", self.analysis)
        self.save("reviews", self.review)
        packet = review_paper(self.library, self.batch, "0001")
        self.review.update(review_id=packet["review_id"], reviewer="Reviewer")
        self.review["questions"][0].update(answer="The encoder output is corrected by subtracting drift.",
                                           verdict="supported", reason="The flow matches page two.")
        self.save("reviews", self.review)
        self.assertEqual(review_paper(self.library, self.batch, "0001", report=True)["status"], "supported")
        self.save("results", self.analysis | {"summary": "An altered summary"})
        self.assertFalse(self.library.import_analyses(self.batch, apply=True)["imported"])
        self.save("results", self.analysis)
        self.save("reviews", self.review | {"questions": [self.review["questions"][0] | {"expected": "Changed"}]})
        self.assertFalse(self.library.import_analyses(self.batch, apply=True)["imported"])
        self.save("reviews", self.review)
        self.assertEqual(self.library.import_analyses(self.batch, apply=True)["imported"], ["0001"])
        stored = self.library.get("0001")["analyses"][0]["content"]
        self.assertEqual(stored["assessment"]["questions"], packet["questions"])
        self.assertNotIn("nuisance", json.dumps(stored))
        self.assertEqual(self.library.search("constructed", scope="analysis")["total"], 0)
        self.library.save_analysis("0001", stored | {"summary": "Revised"}, 2)
        self.assertIsNone(findings(self.library, "0001")["assessment"])
