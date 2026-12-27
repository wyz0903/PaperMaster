"""Check the portable skill's public search and local school preferences."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from skill.scripts.find_papers import access, paper, search_url
from skill.scripts.verify_papers import compare, crossref, verify


class AcquisitionTests(unittest.TestCase):
    def test_identifiers_and_search_terms_stay_on_openalex(self):
        doi = "10.1234/test.5"
        for value in (doi, f"doi: {doi}", f"https://doi.org/{doi}"):
            self.assertEqual(urlparse(search_url(value, 2)).path, f"/works/https://doi.org/{doi}")
        query = "接触控制 & sensing"
        url = urlparse(search_url(query, 4))
        self.assertEqual(url.hostname, "api.openalex.org")
        self.assertEqual(parse_qs(url.query)["search"], [query])
        self.assertEqual(parse_qs(url.query)["per_page"], ["4"])

    def test_publisher_without_open_copy_and_multiple_repository_locations(self):
        work = {"doi": "https://doi.org/10.1234/test", "locations": [
            {"is_oa": False, "pdf_url": "https://example.org/paid.pdf"},
        ]}
        self.assertEqual(paper(work)["publication"], work["doi"])
        self.assertEqual(paper(work)["open_copies"], [])
        work["locations"].extend([
            {"is_oa": True, "landing_page_url": "https://example.edu/item"},
            {"is_oa": True, "pdf_url": "https://example.edu/article.pdf", "version": "acceptedVersion"},
            {"is_oa": True, "pdf_url": "https://example.edu/article.pdf", "version": "acceptedVersion"},
        ])
        copies = paper(work)["open_copies"]
        self.assertEqual([item["kind"] for item in copies], ["file", "landing_page"])
        self.assertEqual(copies[0]["reported_version"], "acceptedVersion")

    def test_local_access_reads_only_the_school_preferences(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", APPDATA=folder):
            self.assertEqual(access(), {})
            path = Path(folder) / "PaperMaster" / "preferences.json"
            path.parent.mkdir()
            for browser in ("chrome", "edge"):
                expected = {"browser": browser, "institution": "示例大学"}
                path.write_text(json.dumps({"theme": "dark", "access": {**expected, "portal": "https://library.example.edu/"}}),
                                encoding="utf-8")
                self.assertEqual(access(), expected)

    def test_published_landing_page_precedes_accepted_and_preprint_files(self):
        copies = paper({"id": "test", "locations": [
            {"is_oa": True, "pdf_url": "https://example.org/preprint", "version": "submittedVersion"},
            {"is_oa": True, "pdf_url": "https://example.org/accepted", "version": "acceptedVersion"},
            {"is_oa": True, "landing_page_url": "https://example.org/published", "version": "publishedVersion"},
        ]})["open_copies"]
        self.assertEqual([item["reported_version"] for item in copies],
                         ["publishedVersion", "acceptedVersion", "submittedVersion"])


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.record = dict(id="0001", title="Robot contact", authors=["Alice Chen"], doi="10.1234/abc",
                           venue="", year=2025, revision=1, version_type="published", status="active")
        self.candidate = crossref({
            "DOI": "10.1234/ABC", "title": ["Robot <i>contact</i>"], "type": "journal-article",
            "author": [{"given": "Alice", "family": "Chen"}], "container-title": ["Robotics"],
            "published-online": {"date-parts": [[2024]]}, "published-print": {"date-parts": [[2025]]},
            "volume": "3", "issue": "1",
        })

    def test_issue_year_and_empty_fields_are_separate_from_conflicts(self):
        report = compare(self.record, [self.candidate])
        self.assertEqual(report["status"], "can_fill")
        self.assertEqual(report["missing"], {"venue": "Robotics"})
        self.assertEqual(report["reference"]["online_year"], 2024)
        for changes, status in [
            ({"doi": ""}, "title_match_review"), ({"year": 2024}, "conflict"),
            ({"title": "A different paper"}, "identity_conflict"), ({"revision": 2}, "review"),
            ({"authors": ["Another Author"]}, "conflict"), ({"version_type": "preprint"}, "version_review"),
            ({"version_type": "early access"}, "version_review"), ({"version_type": "accepted"}, "version_review"),
        ]:
            with self.subTest(changes=changes):
                self.assertEqual(compare({**self.record, **changes}, [self.candidate])["status"], status)

    def test_missing_ambiguous_or_incomplete_sources_require_review(self):
        self.assertEqual(compare(self.record, [])["status"], "no_match")
        self.assertEqual(compare(self.record, [self.candidate] * 2)["status"], "ambiguous")
        self.assertEqual(compare(self.record, [dict(self.candidate, authors=[])])["status"], "review")

    def test_preview_and_revision_conflict(self):
        with patch("skill.scripts.verify_papers.lookup", return_value=[self.candidate]), \
                patch("skill.scripts.verify_papers.command", return_value=self.record) as command:
            verify(["papermaster"], "0001", False)
            self.assertEqual(command.call_count, 1)
            command.side_effect = [self.record, ValueError("revision_conflict")]
            with self.assertRaisesRegex(ValueError, "revision_conflict"):
                verify(["papermaster"], "0001", True)
            self.assertEqual(command.call_args.args[-2:], ("--revision", "1"))
