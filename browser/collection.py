"""Run confirmed downloads in order, recording each outcome before the next request."""
import base64
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.parse import urlsplit

from papermaster.bibliography import cover_page
from papermaster.library import Library, open_pdf, title_key
from skill.scripts import find_papers, school_login
from skill.scripts.download_papers import IEEE, PLATFORMS, database
from skill.scripts.paper_network import fetch_bytes


MAX_FILE = 64 * 1024 * 1024


def existing(library, paper, source):
    with library.connect() as db:
        rows = db.execute("""SELECT id,doi,version_type,metadata,file_path FROM documents
            WHERE status='active' AND (title_key=? OR (doi!='' AND doi=?))""",
                          (title_key(paper["title"]), paper["doi"]))
        for row in rows:
            if not row["file_path"] or not (library.root / row["file_path"]).is_file():
                continue
            if row["doi"] and paper["doi"] and row["doi"] != paper["doi"]:
                continue
            saved = json.loads(row["metadata"]).get("source_urls", [])
            if (row["version_type"] == "published" and row["doi"] and row["doi"] == paper["doi"]
                    or source in saved):
                return row["id"]


def checked_import(library, paper, source, data):
    if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
        raise ValueError("The response is not a complete PDF.")
    with open_pdf(data) as pdf:
        if not pdf.is_pdf or pdf.needs_pass or not pdf.page_count:
            raise ValueError("The file has no readable pages.")
        page = pdf[0].get_text()
        if pdf.page_count > 1 and cover_page(page):
            page = pdf[1].get_text()
        heading = page[:2400]
        if re.search(r"(?im)^\s*(?:supplement(?:al|ary)? (?:materials?|information|appendix)|supporting information)\b",
                     heading[:350]):
            raise ValueError("The file is supplementary material.")
        expected = title_key(paper["title"])
        if not expected or expected not in title_key(heading):
            raise ValueError("The selected title does not match the first page.")
    metadata = {"title": paper["title"], "source_urls": [source]}
    if urlsplit(source).hostname == "arxiv.org":
        arxiv = re.fullmatch(r"/pdf/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?", urlsplit(source).path)
        if arxiv and re.search(r"arxiv:\s*" + re.escape(arxiv[1]) + r"(?:v\d+)?\b", page, re.I):
            metadata["version_type"] = "preprint"
    if paper["doi"] and re.search(re.escape(paper["doi"]) + r"(?![\w/])", heading, re.I):
        metadata["doi"] = paper["doi"]
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "article.pdf"
        file.write_bytes(data)
        record = library.import_pdf(file, metadata)
    if record.get("status") == "trashed":
        return {"status": "trashed", "id": record["id"], "source": source}
    return {"status": "imported" if record["created"] else "reused", "id": record["id"], "source": source}


def browser_file(domain, article, send, receive, stopped):
    if domain in stopped:
        raise ValueError(PLATFORMS[domain]["name"] + " paused for this batch.")
    send({"type": "article", "article": article})
    data = bytearray()
    while True:
        message = receive()
        if message.get("article") != article:
            raise ValueError("The reply does not match the selected article.")
        if message.get("error"):
            if message["error"].startswith("school ") or message["error"] in (
                    "access", "HTTP 401", "HTTP 403", "HTTP 429", "redirect", "publisher verification"):
                stopped.add(domain)
            raise ValueError(message["error"])
        if message.get("complete"):
            return bytes(data)
        data.extend(base64.b64decode(message["data"], validate=True))
        if len(data) > MAX_FILE:
            raise ValueError("The file exceeds the download limit.")


def collect(paper, stopped, send, receive):
    library = Library()
    errors = []
    for source in paper["urls"]:
        identifier = existing(library, paper, source)
        if identifier:
            return {"status": "reused", "id": identifier, "errors": errors}
        try:
            domain = urlsplit(source).hostname
            if domain in PLATFORMS:
                article = paper["article"] if domain == IEEE else source
                data = browser_file(domain, article, send, receive, stopped)
            else:
                data = fetch_bytes(source, stopped=stopped, limit=MAX_FILE)
            if not data.startswith(b"%PDF-") and b"<html" in data[:1024].lower():
                stopped.add(urlsplit(source).hostname)
                raise ValueError("The server returned a web page instead of the full text.")
            result = checked_import(library, paper, source, data)
            return result | {"errors": errors}
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
            errors.append({"source": source, "error": str(error)})
    return {"status": "failed" if paper["urls"] else "unavailable", "errors": errors}


def progress(batch, state, papers, results):
    return {"type": "batch", "batch": batch, "state": state, "total": len(papers),
            "completed": len(results) - results.count(None),
            "attention": sum(result["status"] not in ("imported", "reused") for result in results if result)}


def process_next(db, owner, send, receive, institutional_sign_in=False):
    row = db.execute("""SELECT id,state,papers,results,stopped FROM batches
        WHERE state='queued' OR (owner=? AND (state='running' OR (state='resuming' AND ?)))
        ORDER BY state='queued', rowid LIMIT 1""", (owner, institutional_sign_in)).fetchone()
    if not row:
        return False
    batch, state, items, saved, paused = row
    resuming = state == "resuming"
    if state != "running":
        with db:
            updated = db.execute("UPDATE batches SET state='running',owner=? WHERE id=? AND state=?",
                                 (owner, batch, state))
        if not updated.rowcount:
            return False
        state = "running"
    papers, results, stopped = json.loads(items), json.loads(saved), set(json.loads(paused))
    index = results.index(None) if None in results else len(results)
    message = progress(batch, state, papers, results)
    domains = {urlsplit(source).hostname for source in papers[index]["urls"]} - stopped
    if institutional_sign_in and any(PLATFORMS.get(domain, {}).get("login") for domain in domains):
        access = find_papers.access()
        entity = school_login.identity_provider(access)
        if access.get("automaticSignIn") and entity:
            message["institutionalSignIn"] = "restore" if resuming else "if_needed"
            message["entityId"] = entity
    send(message)
    try:
        result = collect(papers[index], stopped, send, receive)
        if result.get("id"):
            record = Library(read_only=True).get(result["id"], fields="version_type,page_count")
            result.update(version_type=record["version_type"], page_count=record["page_count"])
    except (OSError, ValueError, sqlite3.Error) as error:
        result = {"status": "failed", "error": str(error)}
    results[index:index + 1] = [result]
    if len(results) == len(papers) and None not in results:
        state = "complete"
    with db:
        db.execute("UPDATE batches SET state=?,results=?,stopped=? WHERE id=?",
                   (state, json.dumps(results), json.dumps(sorted(stopped)), batch))
    if state == "complete":
        send(progress(batch, state, papers, results))
    return batch


def watch(owner, send, receive, institutional_sign_in=False):
    path = database()
    launch = os.environ.get("PAPERMASTER_EDGE_BATCH")
    close_edge = False
    while True:
        idle = {"type": "idle"}
        if path.is_file():
            with closing(sqlite3.connect(path, timeout=30)) as db:
                batch = process_next(db, owner, send, receive, institutional_sign_in)
                if batch:
                    if batch == launch:
                        close_edge = True
                        launch = None
                    continue
                if close_edge and not db.execute(
                        "SELECT 1 FROM batches WHERE state IN ('queued','running','resuming') LIMIT 1").fetchone():
                    idle["closeEdge"] = True
                    close_edge = False
        # Waiting on the browser pipe also detects a closed browser immediately.
        send(idle)
        if receive().get("type") != "poll":
            return
