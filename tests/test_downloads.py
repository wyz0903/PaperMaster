"""Exercise chat approval and background transfers with an isolated library."""
import base64
from contextlib import closing
import io
import json
from itertools import permutations
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

import pymupdf

from browser import collection, host, install
from papermaster.library import Library
from papermaster import download_papers, paper_network


def document(title):
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((70, 70), title, fontsize=18)
        page.insert_text((70, 105), "Sample Author")
        return pdf.tobytes()


FIRST = {"title": "First selected paper", "url": "https://example.org/first.pdf"}
SECOND = {"title": "Second selected paper", "publication": "https://ieeexplore.ieee.org/document/123456/",
          "open_copies": [{"kind": "file", "url": "https://example.edu/second.pdf"}]}


class PublicDownloadTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder) / "selected library"
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=folder, APPDATA=folder,
                                     PAPERMASTER_LIBRARY=str(Path(folder) / "default")))
        self.fetch = self.enterContext(patch.object(collection, "fetch_bytes", return_value=document(FIRST["title"])))
        self.edge = self.enterContext(patch.object(download_papers, "start_edge"))
        self.worker = self.enterContext(patch("subprocess.Popen"))

    def test_public_worker_only_starts_after_approval_and_keeps_library(self):
        batch = download_papers.submit([FIRST], self.root)["batch"]
        collection.process_public(batch)
        self.fetch.assert_not_called()
        for _ in range(2):
            self.assertEqual(download_papers.decide(batch, "confirm")["state"], "public")
        self.worker.assert_called_once()
        collection.process_public(batch)
        self.edge.assert_not_called()
        result = download_papers.status(batch)
        self.assertEqual(result["state"], "complete")
        self.assertEqual(result["papers"][0]["status"], "imported")
        self.assertEqual(Library(self.root).stats()["active_documents"], 1)
        self.assertFalse((self.root.parent / "default").exists())

    def test_reuse_checks_the_managed_file_for_source_and_identifier_matches(self):
        paper = download_papers.prepare(FIRST, set())
        result = collection.attempt(paper, set(), None, None, self.root)
        library = Library(self.root)
        key = result["id"]
        library.update(key, {"doi": "10.1234/example", "version_type": "published"}, 1)
        Path(library.get(key)["file_path"]).write_bytes(b"damaged")
        other = dict(paper, doi="10.1234/example", urls=["https://example.org/other.pdf"])
        for request in (paper, other):
            with self.subTest(source=request["urls"]):
                result = collection.attempt(request, set(), None, None, self.root)
                self.assertEqual(result["status"], "failed")
                self.assertIn("Restore the original PDF", result["error"])
        self.fetch.assert_called_once()

    def test_public_publisher_file_and_repository_fallback_need_no_browser(self):
        link = "https://link.springer.com/content/pdf/10.1007/sample.pdf"
        paper = {"title": FIRST["title"], "url": link}
        batch = download_papers.submit([paper, SECOND])["batch"]
        self.fetch.side_effect = [document(FIRST["title"]), document(SECOND["title"])]
        download_papers.decide(batch, "confirm")
        collection.process_public(batch)
        self.assertEqual(download_papers.status(batch)["state"], "complete")
        self.assertEqual(self.fetch.call_args_list[0].args[0], link)
        self.edge.assert_not_called()

    def test_missing_components_pause_on_confirmation_until_connected(self):
        batch = download_papers.submit([dict(SECOND, open_copies=[])])["batch"]
        report = download_papers.decide(batch, "confirm")
        self.assertEqual((report["state"], report["phase"]), ("paused", "queued"))
        self.assertIn("School access", report["instruction"])
        self.assertIn(install.EDGE_STORE, report["instruction"])
        with patch.object(download_papers.find_papers, "access", return_value={"browser": "chrome"}):
            self.assertNotIn(install.EDGE_STORE, download_papers.status(batch)["instruction"])
        self.assertIn(batch, report["recovery"])
        self.assertEqual(download_papers.resume(batch)["state"], "paused")
        self.worker.assert_not_called()
        self.edge.assert_not_called()
        collection.watch("profile", lambda event: None, lambda: {})
        self.assertEqual(download_papers.resume(batch)["state"], "queued")
        self.assertEqual(download_papers.decide(batch, "cancel")["state"], "cancelled")

    def test_mixed_batch_pauses_immediately_after_public_work_and_can_resume(self):
        batch = download_papers.submit([dict(SECOND, open_copies=[]), FIRST])["batch"]
        download_papers.decide(batch, "confirm")
        collection.process_public(batch)
        self.edge.assert_not_called()
        report = download_papers.status(batch)
        self.assertEqual(report["state"], "paused")
        self.assertFalse(report["connected"])
        self.assertEqual(report["completed"], 1)
        self.assertEqual(report["papers"][1]["status"], "imported")
        manifest = self.root.parent / "PaperMaster/browser-host/host.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text("{}")
        self.assertEqual(download_papers.resume(batch)["state"], "queued")
        self.edge.assert_called_once_with(batch)
        with closing(download_papers.queue()) as db, db:
            db.execute("UPDATE batches SET updated=unixepoch()-8")
        self.assertEqual(download_papers.status(batch)["state"], "paused")
        self.assertEqual(download_papers.resume(batch)["state"], "queued")
        collection.watch("profile", lambda event: None, lambda: {}, browser="chrome")
        self.assertTrue(download_papers.connected("chrome"))
        self.assertFalse(download_papers.connected("edge"))
        self.assertEqual(download_papers.decide(batch, "cancel")["state"], "cancelled")
        self.assertEqual(download_papers.status(batch)["completed"], 1)
        self.fetch.assert_called_once()

    def test_connected_queue_and_active_transfers_keep_their_time_limits(self):
        batch = download_papers.submit([dict(SECOND, open_copies=[])])["batch"]
        collection.watch("profile", lambda event: None, lambda: {})
        self.assertEqual(download_papers.decide(batch, "confirm")["state"], "queued")
        for state, age, expected in (("queued", 10, "queued"), ("queued", 31, "paused"),
                                     ("running", 40, "running"), ("public", 40, "public"),
                                     ("running", 241, "paused"), ("public", 241, "paused")):
            with closing(download_papers.queue()) as db, db:
                db.execute("UPDATE batches SET state=?,updated=unixepoch()-?", (state, age))
            self.assertEqual(download_papers.status(batch)["state"], expected)

    def test_cancellation_during_transfer_stops_remaining_items(self):
        batch = download_papers.submit([FIRST, dict(FIRST, title="Later")])["batch"]
        download_papers.decide(batch, "confirm")
        def cancel(*args, **kwargs):
            download_papers.decide(batch, "cancel")
            raise OSError("Interrupted")
        self.fetch.side_effect = cancel
        collection.process_public(batch)
        self.assertEqual(download_papers.status(batch)["state"], "cancelled")
        self.fetch.assert_called_once()


class DownloadTests(unittest.TestCase):
    def test_publisher_identifiers_and_links_become_stable_article_addresses(self):
        for value, url in (
            ("10.1007/test-1", "https://link.springer.com/article/10.1007/test-1"),
            ("10.1038/s1234", "https://www.nature.com/articles/s1234"),
            ("10.1002/abc.1", "https://onlinelibrary.wiley.com/doi/10.1002/abc.1"),
            ("10.1145/123.456", "https://dl.acm.org/doi/10.1145/123.456"),
            ("10.1021/acs.test", "https://pubs.acs.org/doi/10.1021/acs.test"),
            ("10.1080/1234.5", "https://www.tandfonline.com/doi/full/10.1080/1234.5"),
            ("10.1177/1234", "https://journals.sagepub.com/doi/10.1177/1234"),
            ("https://linkinghub.elsevier.com/retrieve/pii/S1234567890",
             "https://www.sciencedirect.com/science/article/pii/S1234567890"),
        ):
            with self.subTest(value=value):
                self.assertEqual(download_papers.publisher_page(value), url)
                self.assertEqual(download_papers.publisher_page(url), url)
        for address in ("https://www.nature.com.invalid/articles/abc", "https://pubs.acs.org@evil.com/doi/10.1021/a",
                        "https://dl.acm.org/doi/10.1145/%2e%2e/a", "https://link.springer.com:444/article/10.1007/a"):
            self.assertIsNone(download_papers.publisher_page(address))

    def test_publisher_access_errors_and_resumption_are_independent(self):
        selected = [{"title": title, "doi": doi, "open_copies": []}
                    for title, doi in (("First", "10.1007/test"), ("Second", "10.1002/abc"),
                                       ("Third", "10.1145/123.456"), ("Fourth", "10.1007/example"))]
        batch = download_papers.submit(selected)
        addresses = [item["urls"][0] for item in batch["papers"]]
        download_papers.decide(batch["batch"], "confirm")
        self.step({"article": addresses[0], "error": "access"})
        self.step({"article": addresses[1], "error": "HTTP 429"})
        self.step({"article": addresses[2], "data": base64.b64encode(document("Third"))},
                  {"article": addresses[2], "complete": True})
        self.step()
        self.assertEqual(download_papers.resume(batch["batch"])["completed"], 2)
        settings = {"institution": "Example University", "entityId": "https://id.example.edu/shibboleth",
                    "automaticSignIn": True}
        with patch.object(collection.find_papers, "access", return_value=settings):
            self.step({"article": addresses[0], "data": base64.b64encode(document("First"))},
                      {"article": addresses[0], "complete": True}, institutional_sign_in=True)
            self.assertEqual(self.events[-2]["entityId"], settings["entityId"])
            self.step({"article": addresses[3], "data": base64.b64encode(document("Fourth"))},
                      {"article": addresses[3], "complete": True}, institutional_sign_in=True)
        final = download_papers.status(batch["batch"])["papers"]
        self.assertEqual([item["status"] for item in final], ["imported", "failed", "imported", "imported"])
        self.assertEqual(final[1]["errors"][0]["error"], "HTTP 429")
        self.fetch.assert_not_called()

    def test_sciencedirect_uses_the_crossref_article_identifier(self):
        with patch.object(download_papers, "fetch_bytes", return_value=
                          b'{"message":{"alternative-id":["S1234567890123456"]}}'):
            item = download_papers.prepare({"title": "Sample", "doi": "10.1016/test", "open_copies": []}, set())
        self.assertEqual(item["urls"], ["https://www.sciencedirect.com/science/article/pii/S1234567890123456"])

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(folder) / "library"
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=folder, APPDATA=folder, PAPERMASTER_LIBRARY=str(self.root)))
        self.fetch = self.enterContext(patch.object(collection, "fetch_bytes", return_value=document(FIRST["title"])))
        self.events = []
        # Exercise the browser protocol with a connected profile, including direct-file fallbacks.
        self.route = self.enterContext(patch.object(download_papers, "needs_public_worker", return_value=False))
        self.enterContext(patch.object(download_papers, "connected", return_value=True))

    def step(self, *messages, owner="browser", institutional_sign_in=False):
        with closing(sqlite3.connect(download_papers.database())) as db:
            return collection.process_next(db, owner, self.events.append, iter(messages).__next__, institutional_sign_in)

    @unittest.skipUnless(os.name == "nt", "Edge background startup runs on Windows")
    def test_only_approval_of_a_new_batch_starts_an_absent_edge(self):
        host_file = self.root.parent / "PaperMaster" / "browser-host" / "host.json"
        host_file.parent.mkdir(parents=True)
        host_file.write_text(json.dumps({"allowed_origins": install.ALLOWED_ORIGINS}))
        edge = self.root.parent / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        edge.parent.mkdir(parents=True)
        edge.touch()
        with patch.dict(os.environ, {"ProgramFiles": "", "ProgramFiles(x86)": ""}), \
                patch.object(download_papers.find_papers, "access", return_value={"browser": "edge"}), \
                patch("subprocess.check_output", return_value=b"") as processes, patch("subprocess.Popen") as launch:
            draft = download_papers.submit([FIRST])["batch"]
            download_papers.decide(download_papers.submit([SECOND])["batch"], "cancel")
            launch.assert_not_called()
            download_papers.decide(draft, "confirm")
            profile = self.root.parent / "Microsoft" / "Edge" / "User Data"
            self.assertEqual(launch.call_args.args[0], [
                edge, "--headless=new", f"--user-data-dir={profile}", install.EDGE_ORIGIN + "batch.html#" + draft])
            self.assertEqual(launch.call_args.kwargs["env"]["PAPERMASTER_EDGE_BATCH"], draft)
            self.assertNotEqual(os.environ.get("PAPERMASTER_EDGE_BATCH"), draft)
            download_papers.decide(draft, "confirm")
            processes.return_value = b'"msedge.exe","42"'
            download_papers.decide(download_papers.submit([SECOND])["batch"], "confirm")
            launch.assert_called_once()
            self.assertEqual(processes.call_count, 2)

    @unittest.skipUnless(os.name == "nt", "Edge background startup runs on Windows")
    def test_edge_starts_with_the_last_connected_extension(self):
        directory = self.root.parent / "PaperMaster"
        manifest = directory / "browser-host" / "host.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"allowed_origins": install.ALLOWED_ORIGINS}))
        edge = self.root.parent / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        edge.parent.mkdir(parents=True)
        edge.touch()
        with patch.dict(os.environ, {"ProgramFiles": "", "ProgramFiles(x86)": ""}), \
                patch.object(download_papers.find_papers, "access", return_value={"browser": "edge"}), \
                patch("subprocess.check_output", return_value=b""), patch("subprocess.Popen") as launch:
            for origin in (install.ORIGIN, install.EDGE_ORIGIN):
                collection.watch("browser", self.events.append, lambda: {}, origin=origin)
                download_papers.start_edge("test")
                self.assertEqual(launch.call_args.args[0][-1], origin + "batch.html#test")

    def test_only_the_launching_batch_closes_edge_once_after_all_approved_downloads(self):
        first = download_papers.submit([FIRST])["batch"]
        second = download_papers.submit([FIRST])["batch"]
        download_papers.submit([SECOND])
        for batch in (first, second):
            download_papers.decide(batch, "confirm")
        with patch.dict(os.environ, PAPERMASTER_EDGE_BATCH=first):
            collection.watch("browser", self.events.append, iter([{"type": "poll"}, {}]).__next__)
        completed = [item["batch"] for item in self.events if item.get("state") == "complete"]
        self.assertEqual(completed, [first, second])
        self.assertEqual(self.events[-2:], [{"type": "idle", "closeEdge": first}, {"type": "idle"}])

    @unittest.skipUnless(os.name == "nt" and os.environ.get("PAPERMASTER_TEST_INSTALLED_EDGE"),
                         "Requires Edge and the installed PaperMaster native host")
    def test_installed_edge_imports_and_exits_with_an_isolated_profile(self):
        tasklist = Path(os.environ["SystemRoot"]) / "System32" / "tasklist.exe"
        active = subprocess.check_output([tasklist, "/FI", "IMAGENAME eq msedge.exe", "/FO", "CSV", "/NH"],
                                         creationflags=subprocess.CREATE_NO_WINDOW)
        if b'"msedge.exe"' in active.lower():
            self.skipTest("Edge is already running.")
        folder = self.root.parent
        self.enterContext(patch.dict(os.environ, APPDATA=str(folder)))
        connection = folder / "PaperMaster" / "browser-host" / "host.json"
        connection.parent.mkdir(parents=True)
        connection.write_text(json.dumps({"allowed_origins": [install.ORIGIN]}))
        (connection.parent.parent / "preferences.json").write_text('{"access":{"browser":"edge"}}')
        extension = folder / "extension"
        shutil.copytree(Path(host.__file__).parent / "extension", extension)
        worker = extension / "worker.js"
        content = base64.b64encode(document("Local test article")).decode()
        worker.write_text("""
            const localFetch = self.fetch.bind(self);
            self.fetch = async url => {
              if (url.startsWith('chrome-extension:')) return localFetch(url);
              if (url !== 'https://link.springer.com/content/pdf/10.1007/fixture.pdf')
                throw new Error('Unexpected request');
              return new Response(Uint8Array.fromBase64('%s'), {headers:{'Content-Type':'application/pdf'}});
            };
        """ % content + worker.read_text(encoding="utf-8"), encoding="utf-8")
        launch = subprocess.Popen
        processes = []

        def isolated_launch(args, **options):
            if Path(args[0]).name != "msedge.exe":
                return launch(args, **options)
            self.assertIn("--headless=new", args)
            self.assertIn(f"--user-data-dir={folder / 'Microsoft' / 'Edge' / 'User Data'}", args)
            # Keep the test attached to the process that owns the temporary profile.
            args[1:1] = ["--edge-skip-compat-layer-relaunch", "--no-first-run",
                         "--proxy-server=http://127.0.0.1:9", f"--load-extension={extension}"]
            processes.append(launch(args, **options))
            return processes[0]

        draft = download_papers.submit([{"title": "Local test article", "doi": "10.1007/fixture", "open_copies": []}])
        with patch("subprocess.Popen", side_effect=isolated_launch):
            download_papers.decide(draft["batch"], "confirm")
        self.assertEqual(len(processes), 1)
        with processes[0] as browser:
            try:
                self.assertEqual(browser.wait(timeout=45), 0)
            finally:
                if browser.poll() is None:
                    browser.terminate()
        paper, = download_papers.status(draft["batch"])["papers"]
        self.assertEqual(paper["status"], "imported")
        record = Library(read_only=True).get(paper["id"], fields="title,file_path,page_count")
        self.assertEqual((record["title"], record["page_count"]), ("Local test article", 1))
        self.assertTrue((self.root / record["file_path"]).is_file())

    def test_existing_edge_and_unrelated_launch_do_not_request_exit(self):
        for launch in ("", "another batch"):
            batch = download_papers.submit([FIRST])["batch"]
            download_papers.decide(batch, "confirm")
            with patch.dict(os.environ, PAPERMASTER_EDGE_BATCH=launch):
                collection.watch("browser", self.events.append, lambda: {})
            self.assertEqual(self.events[-1], {"type": "idle"})

    def test_other_profile_still_running_prevents_exit(self):
        first = download_papers.submit([FIRST])["batch"]
        second = download_papers.submit([FIRST])["batch"]
        download_papers.decide(first, "confirm")
        with closing(sqlite3.connect(download_papers.database())) as db, db:
            db.execute("UPDATE batches SET state='running',owner='another' WHERE id=?", (second,))
        with patch.dict(os.environ, PAPERMASTER_EDGE_BATCH=first):
            collection.watch("browser", self.events.append, lambda: {})
        self.assertEqual(self.events[-1], {"type": "idle"})

    def test_denied_and_unavailable_publishers_stop_after_the_first_response(self):
        items = [{"title": "Paper " + str(i), "doi": doi, "open_copies": []}
                 for i, doi in enumerate(("10.1002/a", "10.1002/b", "10.1007/a", "10.1007/b"))]
        batch = download_papers.submit(items)
        download_papers.decide(batch["batch"], "confirm")
        for index, code in ((0, 403), (2, 503)):
            self.step({"article": batch["papers"][index]["urls"][0], "error": f"HTTP {code}",
                       "institutionalSignIn": "returned"})
            self.step()
        result = download_papers.status(batch["batch"])
        self.assertEqual(result["completed"], 4)
        self.assertEqual([p["institutional_sign_in"] for p in result["papers"]], [
            {"onlinelibrary.wiley.com": "returned"}, {}, {"link.springer.com": "returned"}, {}])
        self.assertEqual(sum(event["type"] == "article" for event in self.events), 2)
        with self.assertRaises(ValueError):
            download_papers.resume(batch["batch"])

    def test_single_confirmation_persists_across_disconnect_and_reuses_the_file(self):
        batch = download_papers.submit([FIRST, FIRST, SECOND])
        self.assertEqual(batch["total"], 2)
        with self.assertRaises(ValueError):
            download_papers.decide("wrong", "confirm")
        self.assertEqual(download_papers.status(batch["batch"])["state"], "draft")
        self.assertFalse(self.step())
        self.assertEqual(self.events, [])
        self.assertFalse(self.root.exists())
        self.assertEqual(download_papers.decide(batch["batch"], "confirm")["state"], "queued")
        self.fetch.assert_not_called()
        self.step()
        self.assertEqual(self.events[0]["state"], "running")
        self.assertFalse(self.step(owner="different profile"))
        self.assertEqual(download_papers.decide(batch["batch"], "confirm")["completed"], 1)
        with self.assertRaises(EOFError), closing(sqlite3.connect(download_papers.database())) as db:
            collection.process_next(db, "browser", self.events.append, Mock(side_effect=EOFError))
        self.step({"article": "123456", "data": base64.b64encode(document(SECOND["title"]))},
                  {"article": "123456", "complete": True})
        self.assertFalse(self.step())
        result = download_papers.status(batch["batch"])
        self.assertEqual(result["state"], "complete")
        self.assertEqual([item["status"] for item in result["papers"]], ["imported", "imported"])
        self.assertEqual(Library().get("0002")["metadata"]["source_urls"], [SECOND["publication"]])
        repeat = download_papers.submit([FIRST, SECOND])
        download_papers.decide(repeat["batch"], "confirm")
        self.step()
        self.step()
        self.assertEqual([item["status"] for item in download_papers.status(repeat["batch"])["papers"]],
                         ["reused", "reused"])
        self.fetch.assert_called_once()

    def test_cancel_has_no_download_or_library_side_effects(self):
        batch = download_papers.submit([FIRST])
        download_papers.decide(batch["batch"], "cancel")
        with self.assertRaises(ValueError):
            download_papers.decide(batch["batch"], "confirm")
        self.assertFalse(self.step())
        self.assertFalse(self.root.exists())
        self.fetch.assert_not_called()
        self.assertEqual(download_papers.status(batch["batch"])["state"], "cancelled")

    def test_only_the_confirmed_list_runs_once(self):
        first = download_papers.submit([SECOND])["batch"]
        selected = download_papers.submit([FIRST])["batch"]
        for _ in range(2):
            self.assertEqual(download_papers.decide(selected, "confirm")["state"], "queued")
        self.assertTrue(self.step())
        self.assertEqual(download_papers.decide(selected, "confirm")["state"], "complete")
        self.assertFalse(self.step())
        self.assertEqual(download_papers.status(first)["state"], "draft")
        self.assertEqual([event["batch"] for event in self.events], [selected, selected])
        self.fetch.assert_called_once()

    def test_rate_limit_stops_publisher_and_independent_sources_continue(self):
        third = dict(SECOND, title="Third paper", publication="https://ieeexplore.ieee.org/document/456789/",
                     open_copies=[])
        batch = download_papers.submit([SECOND, third, FIRST])
        self.fetch.side_effect = [document(SECOND["title"]), document(FIRST["title"])]
        download_papers.decide(batch["batch"], "confirm")
        self.step({"article": "123456", "error": "HTTP 429"})
        self.step()
        self.step()
        items = download_papers.status(batch["batch"])["papers"]
        self.assertEqual([item["status"] for item in items], ["imported", "failed", "imported"])
        self.assertEqual(items[0]["source"], SECOND["open_copies"][0]["url"])
        self.assertEqual(sum(event["type"] == "article" for event in self.events), 1)
        self.assertEqual(self.events[-1]["attention"], 1)
        with self.assertRaises(ValueError):
            download_papers.resume(batch["batch"])

    def test_resume_keeps_successes_and_requires_the_same_updated_browser(self):
        second = dict(SECOND, open_copies=[])
        batch = download_papers.submit([FIRST, second, dict(second, title="Third paper", article="123457",
                                                           publication="")])["batch"]
        with self.assertRaises(ValueError):
            download_papers.resume(batch)
        download_papers.decide(batch, "confirm")
        self.step()
        self.step({"article": "123456", "error": "access"})
        self.step()
        self.assertEqual(download_papers.resume(batch)["completed"], 1)
        self.assertFalse(self.step())
        self.assertFalse(self.step(owner="another profile", institutional_sign_in=True))
        settings = {"institution": "Zhejiang University of Technology", "automaticSignIn": True}
        with patch.object(collection.find_papers, "access", return_value=settings):
            self.step({"article": "123456", "data": base64.b64encode(document(SECOND["title"]))},
                      {"article": "123456", "complete": True}, institutional_sign_in=True)
        self.assertEqual(self.events[-2]["institutionalSignIn"], "restore")
        with patch.object(collection.find_papers, "access", return_value={"institution": "Another university",
                                                                         "automaticSignIn": True}):
            self.step({"article": "123457", "error": "school verification"}, institutional_sign_in=True)
        self.assertNotIn("institutionalSignIn", self.events[-3])
        self.assertEqual([item["status"] for item in download_papers.status(batch)["papers"]],
                         ["imported", "imported", "failed"])
        self.fetch.assert_called_once()

    def test_resume_timeout_does_not_download_a_later_success_or_force_sign_in(self):
        second = dict(SECOND, open_copies=[])
        batch = download_papers.submit([second, FIRST])["batch"]
        download_papers.decide(batch, "confirm")
        self.step({"article": "123456", "error": "Transfer failed (TimeoutError)."})
        self.step()
        success = download_papers.status(batch)["papers"][1]
        self.assertEqual(download_papers.resume(batch)["completed"], 1)
        self.assertFalse(self.step(owner="different profile"))
        self.step({"article": "123456", "data": base64.b64encode(document(SECOND["title"]))},
                  {"article": "123456", "complete": True})
        result = download_papers.status(batch)
        self.assertEqual(result["state"], "complete")
        self.assertEqual(result["papers"][1], success)
        self.assertEqual(result["papers"][0]["status"], "imported")
        self.assertFalse(self.step())
        self.fetch.assert_called_once()

    def test_login_page_wrong_title_truncated_file_and_supplement_are_not_imported(self):
        for data in (b"<html>Login</html>", document("Another article"), document(FIRST["title"])[:-15],
                     document("Supporting Information\n" + FIRST["title"])):
            with self.subTest(size=len(data)), self.assertRaises(ValueError):
                collection.checked_import(Library(), FIRST | {"doi": ""}, FIRST["url"], data)
        self.assertFalse(list(self.root.rglob("*.pdf")))

    def test_reimport_reports_recycle_bin(self):
        path = self.root.parent / "PaperMaster" / ("Paper-" + "a" * 36 + ".pdf")
        path.parent.mkdir()
        path.write_bytes(self.fetch.return_value)
        Library().trash(Library().import_pdf(path)["id"], "Test the recycle bin")
        self.assertEqual(host.import_download(str(path))["status"], "trashed")
        paper = download_papers.prepare(FIRST, set())
        self.assertEqual(collection.collect(paper, set(), None, None)["status"], "trashed")

    def test_identifier_resolution_and_missing_results(self):
        with patch.object(download_papers.find_papers, "search", return_value=[SECOND]), \
                patch.object(download_papers, "fetch_bytes", return_value=
                      b'{"message":{"resource":{"primary":{"URL":"https://ieeexplore.ieee.org/document/123456/"}}}}'):
            item = download_papers.prepare("10.1109/test", set())
            self.assertEqual(item["article"], "123456")
        with patch.object(download_papers.find_papers, "search", side_effect=OSError("Offline")):
            items = download_papers.submit(["10.1234/test", FIRST])["papers"]
            self.assertEqual(items[0]["urls"], [])
            self.assertIn("Offline", items[0]["warnings"])

    def test_public_copy_then_publisher_then_separately_registered_preprint(self):
        source = "https://arxiv.org/pdf/2512.12345"
        item = dict(SECOND, authors=["Example Author"], open_copies=[
            {"url": FIRST["url"], "kind": "file", "reported_version": "publishedVersion"}])
        preprint = dict(item, open_copies=[
            {"url": source, "kind": "file", "reported_version": "submittedVersion"}])
        with patch.object(download_papers.find_papers, "search", return_value=[preprint]):
            batch = download_papers.submit([item])
        self.assertEqual(batch["papers"][0]["urls"], [FIRST["url"], SECOND["publication"], source])
        self.fetch.side_effect = [OSError("Offline"), document(SECOND["title"] + "\narXiv:2512.12345v1")]
        download_papers.decide(batch["batch"], "confirm")
        self.step({"article": "123456", "error": "access"})
        result = download_papers.status(batch["batch"])["papers"][0]
        self.assertEqual((result["source"], result["version_type"], result["page_count"]), (source, "preprint", 1))

    def test_version_preference_for_search_and_direct_submissions(self):
        versions = ["publishedVersion", "earlyAccess", "acceptedVersion", "submittedVersion"]
        expected = ["https://example.org/" + version for version in versions]
        for order in permutations(versions):
            locations = [{"is_oa": True, "pdf_url": "https://example.org/" + version, "version": version}
                         for version in order]
            result = download_papers.find_papers.paper({"id": "test", "title": FIRST["title"], "locations": locations})
            with self.subTest(order=order):
                self.assertEqual([copy["url"] for copy in result["open_copies"]], expected)
                result["open_copies"].reverse()
                self.assertEqual(download_papers.prepare(result, set())["urls"], expected)

    def test_publisher_and_repository_domains_do_not_override_explicit_versions(self):
        manuscript = "https://openaccess.thecvf.com/article.pdf"
        item = dict(SECOND, article_version="early access", url="https://arxiv.org/abs/2512.12345",
                    open_copies=[{"url": manuscript, "kind": "file", "reported_version": "acceptedVersion"},
                                 {"url": FIRST["url"], "kind": "file", "reported_version": "publishedVersion"}])
        self.assertEqual(download_papers.prepare(item, set())["urls"],
                         [FIRST["url"], SECOND["publication"], manuscript, "https://arxiv.org/pdf/2512.12345"])

    def test_idle_host_returns_when_the_browser_disconnects(self):
        with self.assertRaises(EOFError):
            collection.watch("browser", self.events.append, Mock(side_effect=EOFError))
        self.assertEqual(self.events, [{"type": "idle"}])


class NetworkTests(unittest.TestCase):
    @patch.object(paper_network, "check_destination")
    @patch.object(paper_network, "getproxies", return_value={"https": "http://proxy.example.org"})
    @patch.object(paper_network, "build_opener")
    def test_direct_first_and_proxy_only_for_transfer_failures(self, build, proxies, check):
        data = io.BytesIO(b"test")
        data.headers = {"Content-Length": "4"}
        build.return_value.open.side_effect = [URLError(TimeoutError()), data]
        self.assertEqual(paper_network.fetch_bytes(FIRST["url"]), b"test")
        self.assertEqual(build.call_args_list[0].args[0].proxies, {})
        self.assertEqual(build.call_args_list[1].args[0].proxies, proxies.return_value)
        stopped = set()
        build.return_value.open.side_effect = HTTPError(FIRST["url"], 403, "Denied", {}, None)
        with self.assertRaises(HTTPError):
            paper_network.fetch_bytes(FIRST["url"], stopped=stopped)
        self.assertEqual(stopped, {"example.org"})
        self.assertEqual(build.call_count, 3)

    def test_redirects_are_checked_before_following(self):
        redirect = paper_network.PublicRedirect({"example.org"})
        for url in ("file:///paper.pdf", "http://example.edu/", "https://127.0.0.1/private",
                    "https://[::1]/", "https://name:pass@example.edu", FIRST["url"], SECOND["publication"]):
            with self.subTest(url=url), self.assertRaises(ValueError):
                redirect.redirect_request(None, None, 302, "", {}, url)
