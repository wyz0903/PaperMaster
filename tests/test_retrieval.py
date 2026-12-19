"""Check selective retrieval, stable paging, and concurrent library access."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from papermaster.library import Library, tokens


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.library = Library(Path(workspace.name))
        for number in range(1, 10):
            record = {"id": f"{number:04d}", "title": "Control" if number % 3 == 1 else "Study",
                      "authors": ["Researcher"], "year": 2010 + number, "abstract": "机器人"}
            pages = ["Control", "Control"] if number % 3 != 0 else ["Other"]
            analyses = [{"author": "A", "summary": "Control"}] if number % 3 == 0 else []
            self.library.add(record, pages, analyses)
        self.library.trash("0008", "Retired")
        with self.library.connect() as db:
            db.execute("UPDATE documents SET created_at='2026-12-12T12:00:00+00:00'")
            db.execute("UPDATE documents SET created_at='2026-12-12T11:59:59+00:00' WHERE id='0001'")

    def test_session_recovers_after_error_and_sees_external_changes(self):
        other = Library(self.library.root)
        with self.library.session():
            with self.assertRaises(ValueError):
                self.library.read("0001", 3)
            self.assertEqual(self.library.stats()["active_documents"], 8)
            other.add({"id": "Z", "title": "Control"}, ["First", "Second"])
            self.assertEqual(self.library.stats()["active_documents"], 9)
            result = self.library.read("Z", 2)
            self.assertEqual(result["pages"][0]["evidence_id"], "Z:page:2")
            self.assertEqual(self.library.search("Second")["results"][0]["id"], "Z")

    def test_reindex_preserves_metadata_precedence_and_page_ranking(self):
        self.assertEqual(tokens("ＦＴＳ5：模型预测 x_2 中"), "fts5 模型 型预 预测 x 2 中")
        ranks = ("default", "evidence")
        before = [self.library.search("Control", rank=rank) for rank in ranks]
        for _ in range(2):
            self.assertEqual(self.library.reindex(), {"documents": 9, "pages": 15, "analyses": 3})
            self.assertEqual([self.library.search("Control", rank=rank) for rank in ranks], before)
        self.assertEqual(before[0]["results"][0]["match_source"], "metadata")
        self.assertEqual(before[1]["results"][0]["match_source"], "fulltext")

    def test_bibtex_batch_order_and_special_characters(self):
        self.library.add({"id": "Z", "title": r"A\B & {C} costs $10_0 #1"})
        result = self.library.export_bibtex(["Z", "0001"])
        self.assertIn(r"A\textbackslash{}B \& \{C\} costs \$10\_0 \#1", result)
        self.assertLess(result.index("@article{Z"), result.index("@article{0001"))
        with self.assertRaisesRegex(ValueError, "Unknown document: missing"):
            self.library.export_bibtex(["Z", "missing"])

    def test_filtered_counts_and_import_time_boundary(self):
        with patch("papermaster.library.now", return_value="2026-12-13T12:00:00+00:00"):
            filters = {"recent": 1, "without_analysis": True, "ids_only": True}
            listing = self.library.list(**filters)
            self.assertEqual(listing["results"], ["0007", "0005", "0004", "0002"])
            self.assertEqual(self.library.list(status="trashed", **filters)["results"], ["0008"])
            search = self.library.search("机器人", **filters)
            self.assertEqual(search["total"], listing["total"])
            self.assertEqual(set(search["results"]), set(listing["results"]))
            self.assertEqual(self.library.search("Control", scope="analysis", **filters)["total"], 0)
            self.assertEqual(self.library.list(offset=30, **filters)["total"], 4)
            past = self.library.search("机器人", offset=30, **filters)
            self.assertEqual((past["total"], past["results"], past["next_offset"]), (4, [], None))
            self.library.save_analysis("0002", {"author": "B", "summary": "Notes"}, 1)
            self.assertEqual(self.library.list(**filters)["total"], 3)
            self.assertEqual(self.library.search("机器人", **filters)["total"], 3)

    def test_combined_pages_match_full_result_and_selected_fields(self):
        for query in ("Control", "机器人"):
            for scope in ("all", "metadata", "analysis", "fulltext"):
                fetch = lambda **options: self.library.search(query, scope=scope, **options)
                complete = fetch(limit=200)
                page, items = 0, []
                while page is not None:
                    partial = fetch(limit=2, offset=page)
                    self.assertEqual(partial["total"], complete["total"])
                    items.extend(partial["results"])
                    page = partial["next_offset"]
                self.assertEqual(items, complete["results"])
                self.assertEqual(len(items), complete["total"])
                self.assertEqual(fetch(ids_only=True)["results"], [item["id"] for item in items])
                names = ("id", "score", "page", "analysis_id", "analysis_author", "match_source", "revision")
                expected = [{name: item[name] for name in names if name in item} for item in items]
                self.assertEqual(fetch(fields=names)["results"], expected)
                self.assertEqual(fetch(fields="snippet")["results"],
                                 [{"id": item["id"], "snippet": item["snippet"]} for item in items])
        self.assertEqual(self.library.list(offset=2, limit=3, ids_only=True)["results"], ["0003", "0004", "0005"])

    def test_phrases_and_field_constraints(self):
        self.library.add({"id": "A", "title": "Action-chunking", "authors": ["Alice Green", "Bob"],
                          "doi": "10.1234/abc", "venue": "Robotics", "abstract": "Sample finding"},
                         ["Action task", "Action chunking"])
        self.library.add({"id": "B", "title": "Action with chunking", "abstract": "Action chunking"})
        self.library.add({"id": "C", "title": "Chunking", "abstract": "Action"})
        search = self.library.search
        self.assertEqual(search("action chunking", field="title")["total"], 2)
        self.assertEqual(search("action chunking", phrase=True, field="title", ids_only=True)["results"], ["A"])
        self.assertEqual(search("action chunking", phrase=True, field="abstract", ids_only=True)["results"], ["B"])
        self.assertEqual(search("Green Bob", phrase=True, field="authors")["total"], 0)
        for field, term in (("authors", "Alice"), ("venue", "Robotics"), ("doi", "10.1234/abc")):
            self.assertEqual(search(term, field=field, ids_only=True)["results"], ["A"])
        self.assertEqual(search("action chunking", phrase=True, scope="fulltext", field="title")["total"], 1)
        for invalid in ({"field": "metadata"}, {"rank": "bad"}):
            with self.assertRaises(ValueError):
                search("test", **invalid)

    def test_evidence_ranking_preserves_page_identity_and_continuation(self):
        query = "Control"
        normal = self.library.search(query)
        results = self.library.search(query, rank="evidence", fields="page,evidence_id,match_source")
        self.assertEqual(results["total"], normal["total"])
        self.assertEqual(normal["results"][0]["match_source"], "metadata")
        self.assertEqual(results["results"][0]["match_source"], "fulltext")
        identifiers = []
        for offset in range(0, results["total"], 2):
            identifiers.extend(self.library.search(query, rank="evidence", ids_only=True,
                                                   limit=2, offset=offset)["results"])
        self.assertEqual(identifiers, [item["id"] for item in results["results"]])
        for hit in results["results"]:
            if hit["page"]:
                page = self.library.read(hit["id"], hit["page"])["pages"][0]
                self.assertEqual(hit["evidence_id"], page["evidence_id"])
            else:
                self.assertNotIn("evidence_id", hit)

    def test_chinese_phrase_requires_consecutive_tokens(self):
        self.library.add({"id": "A", "title": "在轨装配"}, ["在轨装配与控制"])
        self.library.add({"id": "B", "title": "装配"}, ["装配 轨装 在轨"])
        self.assertEqual(self.library.search("在轨装配", literal=True, scope="fulltext")["total"], 2)
        result = self.library.search("在轨装配", phrase=True, scope="fulltext", ids_only=True)
        self.assertEqual(result["results"], ["A"])

    def test_projection_avoids_unrequested_columns(self):
        connect = self.library.connect

        def authorize(action, table, column, database, source):
            if action == sqlite3.SQLITE_READ and (table, column) in {
                ("documents", "authors"), ("documents", "metadata"), ("documents", "abstract"),
                ("pages", "text"), ("analyses", "content"),
            }:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        @contextmanager
        def restricted():
            with connect() as db:
                db.set_authorizer(authorize)
                yield db

        with patch.object(self.library, "connect", restricted):
            self.assertEqual(self.library.list(ids_only=True)["total"], 8)
            self.assertEqual(self.library.list(fields="revision")["results"][0], {"id": "0001", "revision": 1})
            self.assertEqual(self.library.search("Control", ids_only=True)["total"], 8)
            hits = self.library.search("Control", fields="title,analysis_author,page,score,revision")["results"]
            self.assertEqual(next(item for item in hits if item["id"] == "0003")["analysis_author"], "A")
            batch = self.library.get_many(["0003", "0001"], fields=["analysis_count", "page_count"])
            self.assertEqual(batch["results"][0], {"id": "0003", "analysis_count": 1, "page_count": 1})

    def test_batch_preserves_order_and_analyses(self):
        identifiers = ["0003", "0002", "0003"]
        batch = self.library.get_many(identifiers, include_analysis=True)
        self.assertEqual(batch["results"], [self.library.get(key) for key in identifiers])
        self.assertEqual(batch["errors"], [])
        for name in ("", "id,,year", "title,unknown", "id FROM documents"):
            with self.assertRaises(ValueError):
                self.library.list(fields=name)
        with self.assertRaises(ValueError):
            self.library.search("test", recent=0)
        with self.assertRaises(ValueError):
            self.library.list(offset=-1)

    def test_count_and_records_use_one_snapshot_during_an_agent_write(self):
        writer = Library(self.library.root)
        connect = self.library.connect
        changes = []

        def on_query(statement):
            if statement.startswith("SELECT d.id") and not changes:
                changes.append(writer.save_analysis("0002", {"author": "B", "summary": "Updated"}, 1))

        @contextmanager
        def reader():
            with connect() as db:
                db.set_trace_callback(on_query)
                yield db

        with patch.object(self.library, "connect", reader):
            before = self.library.list(without_analysis=True, ids_only=True)
        self.assertEqual(len(changes), 1)
        self.assertEqual(before["total"], len(before["results"]))
        self.assertIn("0002", before["results"])
        self.assertNotIn("0002", self.library.list(without_analysis=True, ids_only=True)["results"])
