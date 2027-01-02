"""Prepare a list, record the user's decision in chat and check each download."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
from urllib.parse import parse_qs, quote, unquote, urlsplit
import uuid

from . import find_papers
from .library import library_root
from .paper_network import fetch_bytes, public_host


catalog = Path(__file__).resolve().parents[1] / "browser" / "extension" / "platforms.json"
PLATFORMS = json.loads(catalog.read_text(encoding="utf-8"))
IEEE = "ieeexplore.ieee.org"
SCIENCE_DIRECT = "www.sciencedirect.com"


def database():
    return Path(os.environ["LOCALAPPDATA"]) / "PaperMaster" / "downloads.sqlite3"


def article_number(url):
    link = urlsplit(url)
    if link.hostname != IEEE:
        return None
    match = re.fullmatch(r"/(?:abstract/)?document/([0-9]+)/?", link.path)
    if match:
        return match[1]
    numbers = parse_qs(link.query).get("arnumber", [])
    if len(numbers) == 1 and re.fullmatch("[0-9]+", numbers[0]):
        return numbers[0]


def publisher_page(address):
    """Normalize article pages and direct file links to a stable publisher record."""
    link = urlsplit(address)
    host = link.hostname
    if link.scheme:
        if link.scheme not in ("http", "https") or link.netloc.lower() != host:
            return None
        path = unquote(link.path).rstrip("/")
        if host in (SCIENCE_DIRECT, "linkinghub.elsevier.com"):
            match = re.fullmatch(r"/(?:science/article/(?:abs/)?|retrieve/)pii/([a-zA-Z0-9]+)(?:/pdfft)?", path)
            if match:
                return f"https://{SCIENCE_DIRECT}/science/article/pii/{match[1]}"
            return None
        if host not in PLATFORMS or host == IEEE:
            return None
        if host == "www.nature.com":
            match = re.fullmatch(r"/articles/([a-zA-Z0-9._-]+)", path)
            if match:
                return f"https://{host}/articles/{match[1].removesuffix('.pdf')}"
            return None
        match = re.fullmatch(r"/(?:article|content/pdf|doi(?:/abs|/full|/pdf|/pdfdirect|/epdf)?)/(10\..+)", path)
        if not match:
            return None
        address = match[1].removesuffix(".pdf") if path.startswith("/content/pdf/") else match[1]
    if not re.fullmatch(r"10\.\d{4,9}/[-a-zA-Z0-9_.();:/]+", address) or ".." in address:
        return None
    prefix, suffix = address.split("/", 1)
    for domain, platform in PLATFORMS.items():
        if (not host or domain == host) and prefix in platform.get("prefixes", []):
            identifier = suffix if domain == "www.nature.com" else address
            return "https://" + domain + platform["page"] + identifier


def preprints(title, authors, stopped):
    """Find separately registered preprints with the same title and first author."""
    for work in find_papers.search(title, stopped=stopped):
        if ((work.get("title") or "").casefold() == title.casefold() and work.get("authors")
                and work["authors"][0].casefold() == authors[0].casefold()):
            for copy in work["open_copies"]:
                if copy.get("reported_version") == "submittedVersion":
                    yield copy


def prepare(item, stopped):
    if isinstance(item, str):
        item = {"doi": item}
    if not isinstance(item, dict):
        raise ValueError("Supply paper records or digital object identifiers.")
    title = (item.get("title") or "").strip()
    authors = item.get("authors")
    publication = item.get("publication") or ""
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", item.get("doi") or publication, flags=re.I)
    doi = doi.lower() if re.fullmatch(r"10\.\d{4,9}/\S+", doi) else ""
    if not title and not doi:
        raise ValueError("Include a title or a digital object identifier for each paper.")
    copies = item.get("open_copies")
    ranked = []
    public_files = []
    landing = item.get("landing_page") or publication
    article = article_number(landing) or article_number(item.get("url", "")) or item.get("article")
    publisher = publisher_page(landing) or publisher_page(item.get("url", "")) or publisher_page(doi)
    article_version = item.get("article_version")
    if not article_version and (not item.get("url") or article_number(item["url"])):
        article_version = item.get("reported_version") or item.get("version_type")
    if article and not re.fullmatch("[0-9]+", str(article)):
        raise ValueError("Check the IEEE Xplore article number.")
    warnings = []
    if not title or (copies is None and not publisher and (not item.get("url") or article)):
        try:
            matches = find_papers.search(doi or title, stopped=stopped)
            for match in matches:
                if doi or (match["title"] or "").casefold() == title.casefold():
                    title = title or match["title"]
                    authors = authors or match.get("authors")
                    copies = match["open_copies"]
                    article = article or match.get("article")
                    publisher = publisher or publisher_page(match.get("landing_page", ""))
                    article_version = article_version or match.get("article_version")
                    break
        except (ValueError, OSError) as error:
            warnings.append(str(error))
    if (doi.startswith("10.1109/") and not article) or (doi.startswith("10.1016/") and not publisher):
        try:
            data = json.loads(fetch_bytes("https://api.crossref.org/works/" + quote(doi), stopped=stopped))
            work = data["message"]
            resource = work.get("resource", {}).get("primary", {}).get("URL", "")
            article = article_number(resource)
            publisher = publisher_page(resource)
            if doi.startswith("10.1016/") and not publisher:
                for pii in work.get("alternative-id", []):
                    if re.fullmatch(r"[A-Z][A-Z0-9]{15,18}", pii):
                        publisher = f"https://{SCIENCE_DIRECT}/science/article/pii/{pii}"
                        break
            title = title or next(iter(work.get("title", [])), "")
        except (ValueError, OSError, KeyError) as error:
            warnings.append(str(error))
    if re.fullmatch(r"10\.1371/journal\.pone\.\d+", doi):
        url = f"https://journals.plos.org/plosone/article/file?id={doi}&type=printable"
        ranked.append((find_papers.version_rank("published"), url))
    if (article or doi.startswith("10.1109/")) and authors and title and not any(
            copy.get("reported_version") == "submittedVersion" for copy in copies or []):
        try:
            copies = [*(copies or []), *preprints(title, authors, stopped)]
        except (ValueError, OSError) as error:
            warnings.append(str(error))
    if item.get("url"):
        copies = [{**item, "kind": "file"}, *(copies or [])]
    for copy in copies or []:
        url = re.sub(r"^http://", "https://", copy["url"])
        version = copy.get("reported_version") or copy.get("version_type")
        if number := article_number(url):
            article = article or number
            if str(article) == number:
                article_version = article_version or version
            continue
        if page := publisher_page(url):
            if (copy.get("kind") == "file" and not urlsplit(url).query
                    and re.search(r"(?:\.pdf$|/pdf(?:direct)?/|/pdfft$)", url, re.I)):
                public_host(url)
                public_files.append(url)
                ranked.append((find_papers.version_rank(version or "published"), url))
            ranked.append((find_papers.version_rank(version or "published"), page))
            if page == publisher:
                article_version = article_version or version
            continue
        if urlsplit(url).hostname in PLATFORMS:
            warnings.append("Check the publisher article address.")
            continue
        if url.startswith("https://arxiv.org/abs/"):
            url = url.replace("/abs/", "/pdf/", 1)
        elif copy.get("kind") != "file":
            continue
        try:
            host = public_host(url)
        except ValueError as error:
            warnings.append(str(error))
            continue
        if host == "arxiv.org" and not version:
            version = "preprint"
        ranked.append((find_papers.version_rank(version), url))
    if not title:
        warnings.append("No title was found for this identifier. Submit the title to verify the file.")
        return {"title": doi, "doi": doi, "article": None, "urls": [], "warnings": warnings}
    if article:
        # Check the publisher for its latest version before settling for a manuscript.
        rank = find_papers.version_rank(article_version or "published")
        ranked.append((rank, f"https://ieeexplore.ieee.org/document/{article}/"))
    if publisher:
        ranked.append((find_papers.version_rank(article_version or "published"), publisher))
    ranked.sort(key=lambda candidate: candidate[0])
    return {"title": title, "doi": doi, "article": str(article) if article else None,
            "urls": list(dict.fromkeys(url for _, url in ranked)), "warnings": warnings,
            "public_files": public_files}


def queue():
    db = sqlite3.connect(database(), timeout=30)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS batches(
            id TEXT PRIMARY KEY, state TEXT, papers TEXT, results TEXT, stopped TEXT, owner TEXT,
            updated INTEGER, library TEXT)""")
        if "updated" not in {row[1] for row in db.execute("PRAGMA table_info(batches)")}:
            db.execute("BEGIN IMMEDIATE")
            if "updated" not in {row[1] for row in db.execute("PRAGMA table_info(batches)")}:
                db.execute("ALTER TABLE batches ADD COLUMN updated INTEGER")
                db.execute("ALTER TABLE batches ADD COLUMN library TEXT")
                db.execute("UPDATE batches SET updated=unixepoch()")
    return db


def submit(items, library=None):
    if not isinstance(items, list) or not items:
        raise ValueError("Select at least one paper in a JSON array.")
    papers, stopped = [], set()
    for item in items:
        paper = prepare(item, stopped)
        if paper not in papers:
            papers.append(paper)
    batch = uuid.uuid4().hex
    path = database()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(queue()) as db, db:
        db.execute("INSERT INTO batches VALUES (?, 'draft', ?, '[]', '[]', NULL, unixepoch(), ?)",
                   (batch, json.dumps(papers), str(library_root(library))))
    return status(batch)


def start_edge(batch):
    """Keep the installed extension awake with a tab owned by this launch."""
    manifest = database().parent / "browser-host" / "host.json"
    if sys.platform != "win32" or not manifest.is_file():
        return
    if find_papers.access().get("browser") != "edge":
        return
    tasklist = Path(os.environ["SystemRoot"]) / "System32" / "tasklist.exe"
    processes = subprocess.check_output([tasklist, "/FI", "IMAGENAME eq msedge.exe", "/FO", "CSV", "/NH"],
                                        creationflags=subprocess.CREATE_NO_WINDOW)
    if b'"msedge.exe"' in processes.lower():
        return
    for variable in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if not os.environ.get(variable):
            continue
        edge = Path(os.environ[variable]) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if edge.is_file():
            from browser.install import ALLOWED_ORIGINS
            origins = json.loads(manifest.read_text(encoding="utf-8-sig"))["allowed_origins"]
            if not origins or any(item not in ALLOWED_ORIGINS for item in origins):
                raise ValueError("Reinstall the PaperMaster browser connection.")
            marker = database().parent / "edge.connected"
            previous = marker.read_text(encoding="utf-8") if marker.is_file() else ""
            origin = previous if previous in origins else origins[0]
            profile = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "Edge" / "User Data"
            subprocess.Popen([edge, "--headless=new", f"--user-data-dir={profile}", origin + "batch.html#" + batch],
                             env={**os.environ, "PAPERMASTER_EDGE_BATCH": batch},
                             stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW)
            return


def connected(browser):
    marker = database().parent / (browser + ".connected")
    return marker.is_file() and time.time() - marker.stat().st_mtime < 10


def needs_public_worker(papers):
    return any(not p["urls"] or p.get("public_files") or
               any(urlsplit(url).hostname not in PLATFORMS for url in p["urls"]) for p in papers)


def browser_state(phase):
    manifest = database().parent / "browser-host" / "host.json"
    if manifest.is_file() or connected(find_papers.access().get("browser", "edge")):
        return phase
    return "paused_" + phase


def launch(batch, state):
    if state == "public":
        command = [sys.executable]
        if not getattr(sys, "frozen", False):
            command.extend(["-m", "papermaster"])
        subprocess.Popen([*command, "--process-download", batch], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    elif not state.startswith("paused_"):
        start_edge(batch)


def decide(batch, action):
    current = status(batch)
    if action == "cancel":
        with closing(queue()) as db, db:
            db.execute("""UPDATE batches SET state='cancelled',updated=unixepoch()
                          WHERE id=? AND state!='complete'""", (batch,))
        result = status(batch)
        if result["state"] == "complete":
            raise ValueError("This batch already finished.")
        return result
    if current["state"] == "cancelled":
        raise ValueError("Cannot confirm a cancelled batch.")
    if current["state"] == "draft":
        state = "public" if needs_public_worker(current["papers"]) else browser_state("queued")
        with closing(queue()) as db, db:
            updated = db.execute("UPDATE batches SET state=?,updated=unixepoch() WHERE id=? AND state='draft'",
                                 (state, batch))
        if updated.rowcount:
            launch(batch, state)
    return status(batch)


def resume(batch):
    """Resume interrupted requests in the approving browser profile."""
    current = status(batch)
    if current["state"] == "paused":
        phase = current["phase"]
        if phase != "public" and browser_state(phase) != phase:
            return current
        with closing(queue()) as db, db:
            updated = db.execute("""UPDATE batches SET state=?,updated=unixepoch()
                                    WHERE id=? AND state=?""", (phase, batch, "paused_" + phase))
        if updated.rowcount:
            launch(batch, phase)
        return status(batch)
    if current["state"] != "complete":
        raise ValueError("Only finished attempts can be resumed.")
    pending, sign_in = set(), set()
    paused = []
    for index, paper in enumerate(current["papers"]):
        if paper.get("status") != "failed":
            continue
        for error in paper.get("errors", []):
            domain = urlsplit(error["source"]).hostname
            if domain not in PLATFORMS:
                continue
            reason = error["error"]
            if reason.startswith("school ") or reason in ("access", "HTTP 401", "publisher verification"):
                sign_in.add(domain)
                pending.add(index)
            elif reason == "Transfer failed (TimeoutError).":
                pending.add(index)
            elif reason == PLATFORMS[domain]["name"] + " paused for this batch.":
                paused.append((index, domain))
    if not pending:
        raise ValueError("No interrupted publisher requests to resume.")
    with closing(sqlite3.connect(database(), timeout=60)) as db, db:
        saved, stopped = db.execute("SELECT results,stopped FROM batches WHERE id=?", (batch,)).fetchone()
        results, stopped = json.loads(saved), json.loads(stopped)
        stopped = [domain for domain in stopped if domain not in sign_in]
        pending.update(index for index, domain in paused if domain in sign_in)
        for index in pending:
            results[index] = None
        state = browser_state("resuming" if sign_in else "running")
        updated = db.execute("""UPDATE batches SET state=?,results=?,stopped=?,updated=unixepoch()
                      WHERE id=? AND state='complete' AND owner IS NOT NULL AND results=?""",
                   (state, json.dumps(results), json.dumps(stopped), batch, saved))
    if updated.rowcount:
        launch(batch, state)
    return status(batch)


def status(batch):
    if not database().exists():
        raise ValueError("No download batches have been submitted.")
    with closing(queue()) as db, db:
        row = db.execute("SELECT state,papers,results,updated,library FROM batches WHERE id=?", (batch,)).fetchone()
        if not row:
            raise ValueError("Unknown download batch.")
        state, items, saved, updated, library = row
        phase = state.removeprefix("paused_")
        connection = {}
        if phase in ("queued", "running", "resuming"):
            browser = find_papers.access().get("browser", "edge")
            connection = {"browser": browser, "connected": connected(browser)}
        timeout = {"running": 240, "public": 240}.get(state)
        if state in ("queued", "resuming"):
            timeout = 30 if connection["connected"] else 8
        if timeout and int(time.time()) - updated >= timeout:
            changed = db.execute("""UPDATE batches SET state='paused_' || state
                                    WHERE id=? AND state=? AND updated=?""", (batch, state, updated))
            if changed.rowcount:
                state = "paused_" + state
    papers, results = json.loads(items), json.loads(saved)
    for paper, result in zip(papers, results):
        if result:
            paper.update(result)
    report = {"batch": batch, "state": state, "total": len(papers), "library": library,
              "completed": len(results) - results.count(None), "papers": papers}
    if state == "cancelled":
        report["instruction"] = "Remaining papers cancelled. A transfer already in progress may finish."
    if state.startswith("paused_"):
        report.update(state="paused", phase=phase, recovery=f"Run papermaster download resume {batch} or cancel this batch.")
    report.update(connection)
    if connection.get("connected") is False:
        instruction = "Open School access in PaperMaster and install or update the browser components. "
        if connection["browser"] == "edge":
            from browser.install import EDGE_STORE
            instruction += f"Enable PaperMaster in Microsoft Edge from {EDGE_STORE}. "
        report["instruction"] = instruction + "Check the connection in the same browser profile and save."
    return report


def download(args):
    if args.action == "status":
        return status(args.batch)
    if args.action == "resume":
        return resume(args.batch)
    if args.action in ("confirm", "cancel"):
        return decide(args.batch, args.action)
    data = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
    return submit(json.loads(data), args.library)
