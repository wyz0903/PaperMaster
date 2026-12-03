"""Shared database operations for the desktop application and research agents."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unicodedata


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False)


def normalize(value):
    return unicodedata.normalize("NFKC", value).casefold()


def title_key(value):
    return "".join(c for c in normalize(value) if c.isalnum())


def tokens(value):
    parts = []
    for word in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+", normalize(value)):
        if re.fullmatch(r"[\u3400-\u9fff]+", word):
            parts.extend(word[i:i + 2] for i in range(max(1, len(word) - 1)))
        else:
            parts.append(word)
    return " ".join(parts)


def doi_key(value):
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value.strip(), flags=re.I).casefold()


def primary_doi(record):
    value = doi_key(record.get("doi", ""))
    provenance = record.get("doi_source", {})
    venue = record.get("venue", "")
    if value.startswith("10.48550/arxiv.") and provenance.get("relation") == "related_version" and venue and "arxiv" not in venue.casefold():
        return ""
    return value


def text_values(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [item for item in value.values() for item in text_values(item)]
    if isinstance(value, list):
        return [item for item in value for item in text_values(item)]
    return []


def translation_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return " ".join(text_values(value.get("text")))
    if isinstance(value, list):
        parts = [translation_text(item) for item in value]
        return " ".join(part for part in parts if part)
    return ""


def metadata_text(record, has_analysis=False):
    metadata = record["metadata"]
    values = [record["title"], record["id"], *record["authors"], record["doi"], record["venue"], record["abstract"],
              metadata.get("doi", ""), *text_values(metadata.get("title_en")),
              translation_text(metadata.get("abstract_translations"))]
    if not has_analysis:
        values.extend(text_values(metadata.get("summary")))
    return " ".join(value for value in values if isinstance(value, str) and value)


ANALYSIS_TEXT_FIELDS = {
    "summary", "content", "sections", "details", "heading", "title", "text", "claim",
    "conditions", "value", "terms", "transfer", "kind", "evidence", "quote", "note",
}


def analysis_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return " ".join(analysis_text(item) for key, item in value.items() if key in ANALYSIS_TEXT_FIELDS)
    if isinstance(value, list):
        return " ".join(analysis_text(item) for item in value)
    return ""


def matching_snippet(text, terms):
    normalized = normalize(text)
    positions = [normalized.find(normalize(term)) for term in terms]
    start = max(0, min((position for position in positions if position >= 0), default=0) - 120)
    return text[start:start + 650]


def strip_organization_fields(value):
    if isinstance(value, dict):
        removed = {"categories", "tags", "collections", "classification_source", "collection_notes"}
        return {key: strip_organization_fields(item) for key, item in value.items() if key not in removed}
    if isinstance(value, list):
        return [strip_organization_fields(item) for item in value]
    return value


class Library:
    def __init__(self, root=None):
        self.root = Path(root or os.environ.get("PAPERMASTER_LIBRARY") or Path.home() / "PaperMasterLibrary").resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.database = self.root / "library.sqlite3"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, authors TEXT NOT NULL DEFAULT '[]',
                    year INTEGER, doi TEXT NOT NULL DEFAULT '', venue TEXT NOT NULL DEFAULT '',
                    abstract TEXT NOT NULL DEFAULT '',
                    metadata TEXT NOT NULL DEFAULT '{}',
                    file_path TEXT NOT NULL DEFAULT '', source_path TEXT NOT NULL DEFAULT '',
                    file_sha256 TEXT NOT NULL DEFAULT '',
                    title_key TEXT NOT NULL, version_type TEXT NOT NULL DEFAULT 'unknown',
                    status TEXT NOT NULL DEFAULT 'active', canonical_id TEXT REFERENCES documents(id),
                    revision INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pages (
                    document_id TEXT REFERENCES documents(id), number INTEGER, text TEXT NOT NULL,
                    text_source TEXT NOT NULL, PRIMARY KEY(document_id,number)
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS metadata_fts USING fts5(document_id UNINDEXED, text);
                CREATE VIRTUAL TABLE IF NOT EXISTS page_fts USING fts5(document_id UNINDEXED, number UNINDEXED, text);
                CREATE VIRTUAL TABLE IF NOT EXISTS analysis_fts USING fts5(document_id UNINDEXED, analysis_id UNINDEXED, text);
                CREATE TABLE IF NOT EXISTS analyses (
                    id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    author TEXT NOT NULL DEFAULT '', content TEXT NOT NULL,
                    source_fingerprint TEXT NOT NULL DEFAULT '',
                    origin TEXT NOT NULL CHECK (origin IN ('local', 'shared', 'legacy')),
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS analyses_document_author ON analyses(document_id, author);
                CREATE TABLE IF NOT EXISTS changes (
                    id INTEGER PRIMARY KEY, document_id TEXT, action TEXT, detail TEXT, created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS documents_title_key ON documents(title_key);
                CREATE INDEX IF NOT EXISTS documents_doi ON documents(doi);
                CREATE UNIQUE INDEX IF NOT EXISTS documents_source ON documents(source_path) WHERE source_path!='';
            """)
            self._migrate(db)

    def _migrate(self, db):
        columns = {row[1] for row in db.execute("PRAGMA table_info(documents)")}
        if "analysis" not in columns:
            db.execute("CREATE INDEX IF NOT EXISTS documents_file_sha256 ON documents(file_sha256) WHERE file_sha256 != ''")
            db.execute("INSERT OR REPLACE INTO settings VALUES ('schema_version','2')")
            return
        db.execute("PRAGMA foreign_keys=OFF")
        try:
            db.execute("BEGIN IMMEDIATE")
            if "file_sha256" not in columns:
                db.execute("ALTER TABLE documents ADD COLUMN file_sha256 TEXT NOT NULL DEFAULT ''")
            rows = db.execute("SELECT id,metadata,analysis,created_at,updated_at FROM documents").fetchall()
            for row in rows:
                metadata = json.loads(row["metadata"]) if row["metadata"] else {}
                fingerprint = metadata.get("sha256", "") if isinstance(metadata, dict) else ""
                if not (isinstance(fingerprint, str) and re.fullmatch(r"[0-9a-fA-F]{64}", fingerprint)):
                    fingerprint = ""
                else:
                    fingerprint = fingerprint.lower()
                    db.execute("UPDATE documents SET file_sha256=? WHERE id=?", (fingerprint, row["id"]))
                raw = row["analysis"]
                if not raw or raw == "{}":
                    continue
                if db.execute("SELECT 1 FROM analyses WHERE document_id=?", (row["id"],)).fetchone():
                    continue
                content = json.loads(raw)
                if not isinstance(content, dict) or not content:
                    continue
                author = content.get("author") if isinstance(content.get("author"), str) else ""
                source = content.get("pdf_sha256") if isinstance(content.get("pdf_sha256"), str) else ""
                source = source or fingerprint
                generated = content.get("generated_at_utc") if isinstance(content.get("generated_at_utc"), str) else ""
                db.execute(
                    "INSERT INTO analyses(document_id,author,content,source_fingerprint,origin,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                    (row["id"], author, raw, source, "legacy", generated or row["created_at"], row["updated_at"]),
                )
            db.execute("DROP TABLE IF EXISTS analysis_fts")
            db.execute("CREATE VIRTUAL TABLE analysis_fts USING fts5(document_id UNINDEXED, analysis_id UNINDEXED, text)")
            for row in db.execute("SELECT id,document_id,content FROM analyses"):
                text = analysis_text(json.loads(row["content"]))
                if text:
                    db.execute("INSERT INTO analysis_fts VALUES (?,?,?)", (row["document_id"], row["id"], tokens(text)))
            db.execute("ALTER TABLE documents DROP COLUMN analysis")
            db.execute("CREATE INDEX IF NOT EXISTS documents_file_sha256 ON documents(file_sha256) WHERE file_sha256 != ''")
            db.execute("INSERT OR REPLACE INTO settings VALUES ('schema_version','2')")
            if db.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("Foreign key check failed during analysis migration.")
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.execute("PRAGMA foreign_keys=ON")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.database, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _record(self, row):
        result = dict(row)
        for field in ("authors", "metadata"):
            result[field] = json.loads(result[field])
        result["file_path"] = str(self.root / result["file_path"]) if result["file_path"] else ""
        return result

    def _analyses(self, db, identifier):
        rows = db.execute(
            "SELECT id,author,content,source_fingerprint,origin,created_at,updated_at FROM analyses WHERE document_id=? "
            "ORDER BY CASE origin WHEN 'local' THEN 0 WHEN 'legacy' THEN 1 ELSE 2 END, updated_at DESC, id DESC",
            (identifier,),
        ).fetchall()
        return [dict(row) | {"content": json.loads(row["content"])} for row in rows]

    def _insert_analysis(self, db, document_id, content, origin, source_fingerprint="", created_at=None, updated_at=None):
        timestamp = created_at or now()
        author = content.get("author") if isinstance(content, dict) and isinstance(content.get("author"), str) else ""
        cursor = db.execute(
            "INSERT INTO analyses(document_id,author,content,source_fingerprint,origin,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
            (document_id, author, encode(content), source_fingerprint, origin, timestamp, updated_at or timestamp),
        )
        return cursor.lastrowid

    def _document_fingerprint(self, db, row):
        fingerprint = row["file_sha256"]
        if fingerprint:
            return fingerprint
        if not row["file_path"]:
            return ""
        path = (self.root / row["file_path"]).resolve()
        if not path.is_file():
            return ""
        fingerprint = file_sha256(path)
        db.execute("UPDATE documents SET file_sha256=? WHERE id=?", (fingerprint, row["id"]))
        return fingerprint

    def _index(self, db, identifier):
        row = db.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone()
        record = self._record(row)
        analyses = db.execute("SELECT id,content FROM analyses WHERE document_id=?", (identifier,)).fetchall()
        db.execute("DELETE FROM metadata_fts WHERE document_id=?", (identifier,))
        text = metadata_text(record, bool(analyses))
        db.execute("INSERT INTO metadata_fts VALUES (?,?)", (identifier, tokens(text)))
        db.execute("DELETE FROM analysis_fts WHERE document_id=?", (identifier,))
        for analysis in analyses:
            analysis_content = analysis_text(json.loads(analysis["content"]))
            if analysis_content:
                db.execute("INSERT INTO analysis_fts VALUES (?,?,?)", (identifier, analysis["id"], tokens(analysis_content)))

    def _change(self, db, identifier, action, detail):
        db.execute("INSERT INTO changes(document_id,action,detail,created_at) VALUES (?,?,?,?)",
                   (identifier, action, encode(detail), now()))

    def reindex(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM metadata_fts")
            db.execute("DELETE FROM page_fts")
            db.execute("DELETE FROM analysis_fts")
            rows = db.execute("SELECT id FROM documents ORDER BY length(id),id").fetchall()
            pages = analyses = 0
            for row in rows:
                self._index(db, row["id"])
                page_rows = db.execute("SELECT number,text FROM pages WHERE document_id=? ORDER BY number", (row["id"],)).fetchall()
                db.executemany("INSERT INTO page_fts VALUES (?,?,?)",
                               [(row["id"], page["number"], tokens(page["text"])) for page in page_rows])
                pages += len(page_rows)
                analyses += db.execute("SELECT count(*) FROM analyses WHERE document_id=?", (row["id"],)).fetchone()[0]
        return {"documents": len(rows), "pages": pages, "analyses": analyses}

    def reserve_identifier(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM settings WHERE key='document_counter'").fetchone()
            number = int(row[0]) + 1 if row else 1
            db.execute("INSERT OR REPLACE INTO settings VALUES ('document_counter',?)", (str(number),))
        return f"{number:04d}"

    def get(self, identifier, include_analysis=True):
        with self.connect() as db:
            row = db.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone()
            if not row:
                raise ValueError(f"Unknown document: {identifier}")
            result = self._record(row)
            result["page_count"] = db.execute("SELECT count(*) FROM pages WHERE document_id=?", (identifier,)).fetchone()[0]
            result["analysis_count"] = db.execute("SELECT count(*) FROM analyses WHERE document_id=?", (identifier,)).fetchone()[0]
            if include_analysis:
                result["analyses"] = self._analyses(db, identifier)
            return result

    def stats(self):
        with self.connect() as db:
            return {"library": str(self.root), "active_documents": db.execute("SELECT count(*) FROM documents WHERE status='active'").fetchone()[0],
                    "trashed_documents": db.execute("SELECT count(*) FROM documents WHERE status='trashed'").fetchone()[0],
                    "pages": db.execute("SELECT count(*) FROM pages p JOIN documents d ON d.id=p.document_id WHERE d.status='active'").fetchone()[0],
                    "analyzed_documents": db.execute("SELECT count(DISTINCT a.document_id) FROM analyses a JOIN documents d ON d.id=a.document_id WHERE d.status='active'").fetchone()[0],
                    "analyses": db.execute("SELECT count(*) FROM analyses a JOIN documents d ON d.id=a.document_id WHERE d.status='active'").fetchone()[0]}

    def list(self, status="active", limit=100, offset=0):
        limit = max(1, min(int(limit), 2000))
        with self.connect() as db:
            where, params = "d.status=?", [status]
            total = db.execute(f"SELECT count(*) FROM documents d WHERE {where}", params).fetchone()[0]
            rows = db.execute(f"SELECT d.id,d.title,d.authors,d.year,d.venue,d.doi,d.version_type,d.revision FROM documents d WHERE {where} ORDER BY length(d.id),d.id LIMIT ? OFFSET ?", [*params, limit, offset]).fetchall()
            results = [dict(row) | {"authors": json.loads(row["authors"])} for row in rows]
            return {"total": total, "results": results, "next_offset": offset + len(results) if offset + len(results) < total else None}

    def search(self, query, scope="all", limit=30, offset=0, literal=False):
        if scope not in {"all", "metadata", "fulltext", "analysis"}:
            raise ValueError("Scope must be all, metadata, fulltext, or analysis.")
        words = tokens(query).split()
        if not words:
            return {"query": query, "scope": scope, "expanded_terms": [], "results": [], "next_offset": None}
        remaining = normalize(query)
        expanded, clauses = [], []
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key='term_groups'").fetchone()
        groups = json.loads(row[0]) if row and not literal else []
        alternatives = sorted(((term, group) for group in groups for term in group), key=lambda item: len(item[0]), reverse=True)
        for term, group in alternatives:
            pattern = re.escape(normalize(term))
            if re.fullmatch(r"[\x00-\x7f]+", term):
                pattern = r"(?<!\w)" + pattern + r"(?!\w)"
            if re.search(pattern, remaining):
                phrases = [tokens(value) for value in group if tokens(value)]
                clauses.append("(" + " OR ".join(f'"{value}"' for value in phrases) + ")")
                expanded.extend(group)
                remaining = re.sub(pattern, " ", remaining)
        clauses.extend(f'"{word}"' for word in tokens(remaining).split())
        expression = " AND ".join(clauses)
        tables = {"metadata": "metadata_fts", "fulltext": "page_fts", "analysis": "analysis_fts"}
        hits = []
        limit = max(1, min(int(limit), 200))
        with self.connect() as db:
            for kind, table in tables.items():
                if scope not in {"all", kind}:
                    continue
                condition, params = "d.status='active'", [expression]
                if kind == "analysis":
                    rows = db.execute(f"""WITH matches AS MATERIALIZED (
                        SELECT d.id,d.title,d.authors,d.year,d.venue,d.revision,NULL AS page,
                               f.analysis_id AS analysis_id,a.author AS analysis_author,bm25(analysis_fts) AS score
                        FROM analysis_fts f JOIN documents d ON d.id=f.document_id JOIN analyses a ON a.id=f.analysis_id
                        WHERE analysis_fts MATCH ? AND {condition}),
                        ranked AS (SELECT *,row_number() OVER(PARTITION BY id ORDER BY score,analysis_id) AS rank FROM matches)
                        SELECT id,title,authors,year,venue,revision,page,analysis_id,analysis_author,score FROM ranked WHERE rank=1
                        ORDER BY score,id LIMIT ?""", [*params, offset + limit + 1]).fetchall()
                else:
                    page = "CAST(f.number AS INTEGER)" if kind == "fulltext" else "NULL"
                    rows = db.execute(f"""WITH matches AS MATERIALIZED (
                        SELECT d.id,d.title,d.authors,d.year,d.venue,d.revision,{page} AS page,bm25({table}) AS score
                        FROM {table} f JOIN documents d ON d.id=f.document_id
                        WHERE {table} MATCH ? AND {condition}),
                        ranked AS (SELECT *,row_number() OVER(PARTITION BY id ORDER BY score,page) AS rank FROM matches)
                        SELECT id,title,authors,year,venue,revision,page,score FROM ranked WHERE rank=1
                        ORDER BY score,id LIMIT ?""", [*params, offset + limit + 1]).fetchall()
                for row in rows:
                    item = dict(row)
                    item["authors"] = json.loads(item["authors"])
                    item["match_source"] = kind
                    if kind == "analysis":
                        analysis_row = db.execute("SELECT content FROM analyses WHERE id=?", (item["analysis_id"],)).fetchone()
                        text = analysis_text(json.loads(analysis_row["content"])) if analysis_row else ""
                    elif kind == "fulltext":
                        text = db.execute("SELECT text FROM pages WHERE document_id=? AND number=?", (item["id"], item["page"])).fetchone()[0]
                    else:
                        source = self._record(db.execute("SELECT * FROM documents WHERE id=?", (item["id"],)).fetchone())
                        has_analysis = db.execute("SELECT 1 FROM analyses WHERE document_id=? LIMIT 1", (item["id"],)).fetchone() is not None
                        text = metadata_text(source, has_analysis)
                    item["snippet"] = matching_snippet(text, [*expanded, *query.split()])
                    hits.append(item)
        hits.sort(key=lambda item: (0 if item["match_source"] == "metadata" else 1, item["score"], item["id"]))
        seen, results = set(), []
        for item in hits:
            key = item["id"] if scope == "all" else (item["id"], item["page"])
            if key not in seen:
                seen.add(key)
                results.append(item)
        selected = results[offset:offset + limit]
        return {"query": query, "scope": scope, "expanded_terms": list(dict.fromkeys(expanded)), "results": selected,
                "next_offset": offset + limit if len(results) > offset + limit else None}

    def read(self, identifier, first=1, last=None):
        document = self.get(identifier, include_analysis=False)
        last = first if last is None else last
        if first < 1 or last < first or last - first >= 20:
            raise ValueError("Read between 1 and 20 consecutive physical pages.")
        if last > document["page_count"]:
            raise ValueError(f"Document has {document['page_count']} extracted pages.")
        with self.connect() as db:
            rows = db.execute("SELECT number,text,text_source FROM pages WHERE document_id=? AND number BETWEEN ? AND ? ORDER BY number", (identifier, first, last)).fetchall()
        return {"id": identifier, "title": document["title"], "file_path": document["file_path"],
                "pages": [dict(row) | {"evidence_id": f"{identifier}:page:{row['number']}", "low_text": len(row["text"].strip()) < 80} for row in rows]}

    def add(self, record, pages=(), analyses=(), metadata=None, file_sha256="", analysis_origin="local"):
        record = strip_organization_fields(record)
        snapshot = strip_organization_fields(metadata) if metadata is not None else record
        identifier = record.get("id") or self.reserve_identifier()
        title = str(record.get("title", "")).strip()
        if not title:
            raise ValueError("A document title is required.")
        fingerprint = file_sha256 or record.get("file_sha256", "")
        with self.connect() as db:
            if db.execute("SELECT 1 FROM documents WHERE id=?", (identifier,)).fetchone():
                return {"id": identifier, "created": False}
            db.execute("INSERT INTO documents(id,title,authors,year,doi,venue,abstract,metadata,file_path,source_path,file_sha256,title_key,version_type,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (identifier, title, encode(record.get("authors", [])), record.get("year"), primary_doi(record),
                        record.get("venue", ""), record.get("abstract", ""), encode(snapshot),
                        record.get("file_path", ""), record.get("source_path", ""), fingerprint, title_key(title),
                        record.get("version_type", "unknown"), now(), now()))
            if identifier.isdigit():
                counter = db.execute("SELECT value FROM settings WHERE key='document_counter'").fetchone()
                number = max(int(identifier), int(counter[0]) if counter else 0)
                db.execute("INSERT OR REPLACE INTO settings VALUES ('document_counter',?)", (str(number),))
            for number, page in enumerate(pages, 1):
                text = page if isinstance(page, str) else page["text"]
                source = "embedded_text" if isinstance(page, str) else page.get("text_source", "embedded_text")
                db.execute("INSERT INTO pages VALUES (?,?,?,?)", (identifier, number, text, source))
                db.execute("INSERT INTO page_fts VALUES (?,?,?)", (identifier, number, tokens(text)))
            for analysis in analyses:
                self._insert_analysis(db, identifier, analysis, analysis_origin, fingerprint)
            self._index(db, identifier)
            self._change(db, identifier, "import", {"source": record.get("source_path", "")})
        return {"id": identifier, "created": True}

    def import_pdf(self, path, metadata=None):
        import pymupdf
        record = dict(metadata or {})
        allowed = {"title", "authors", "year", "doi", "venue", "abstract", "version_type", "source_urls", "metadata_evidence"}
        unsupported = set(record) - allowed
        if unsupported:
            raise ValueError(f"Unsupported import metadata fields: {', '.join(sorted(unsupported))}. Categories, tags, and project collections are not supported.")
        source = Path(path).resolve(strict=True)
        if source.suffix.lower() != ".pdf":
            raise ValueError("Choose a PDF document.")
        with self.connect() as db:
            row = db.execute("SELECT id FROM documents WHERE source_path=?", (str(source),)).fetchone()
        if row:
            return {"id": row[0], "created": False}
        with pymupdf.open(source) as pdf:
            pages = [page.get_text(sort=True) for page in pdf]
            record.setdefault("title", pdf.metadata.get("title", "").strip() or source.stem)
        identifier = self.reserve_identifier()
        record["id"] = identifier
        target = self.root / "papers" / f"{identifier}.pdf"
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            raise ValueError("The document identifier already has a managed file.")
        digest = hashlib.sha256()
        with source.open("rb") as incoming, target.open("xb") as outgoing:
            for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
                digest.update(chunk)
                outgoing.write(chunk)
        fingerprint = digest.hexdigest()
        if source.stat().st_size != target.stat().st_size:
            raise OSError("The imported file size differs from the source file.")
        record["sha256"] = fingerprint
        record.update(file_path=str(target.relative_to(self.root)), source_path=str(source))
        try:
            return self.add(record, pages, file_sha256=fingerprint)
        except sqlite3.IntegrityError:
            with self.connect() as db:
                existing = db.execute("SELECT id FROM documents WHERE source_path=?", (str(source),)).fetchone()
            if not existing:
                raise
            target.unlink()
            return {"id": existing[0], "created": False}

    def import_paths(self, paths, metadata=None, recursive=False):
        sources = []
        for value in paths:
            path = Path(value).resolve()
            if path.is_dir():
                entries = path.glob("**/*" if recursive else "*")
                sources.extend(sorted(item for item in entries if item.is_file() and item.suffix.lower() == ".pdf"))
            else:
                sources.append(path)
        sources = list(dict.fromkeys(sources))
        if not sources:
            raise ValueError("No PDF documents found.")
        if metadata is not None and len(sources) != 1:
            raise ValueError("Metadata can only be supplied with a single PDF.")
        results, errors = [], []
        for source in sources:
            try:
                result = self.import_pdf(source, metadata)
            except (OSError, ValueError) as error:
                errors.append({"path": str(source), "error": str(error)})
            else:
                results.append({"path": str(source), **result})
        if len(sources) == 1 and errors:
            raise ValueError(errors[0]["error"])
        response = {
            "sources": len(sources),
            "imported": sum(1 for item in results if item["created"]),
            "reused": sum(1 for item in results if not item["created"]),
            "results": results,
            "errors": errors,
        }
        if len(results) == 1 and not errors:
            response.update(results[0])
        return response

    def update(self, identifier, changes, expected_revision):
        allowed = {"title", "authors", "year", "doi", "venue", "abstract", "version_type", "metadata"}
        if not changes or set(changes) - allowed:
            raise ValueError("Provide bibliographic fields or version_type.")
        if "title" in changes and not str(changes["title"]).strip():
            raise ValueError("A document title is required.")
        for key in ("authors",):
            if key in changes and (not isinstance(changes[key], list) or any(not isinstance(x, str) for x in changes[key])):
                raise ValueError(f"{key} must be a list of strings.")
        if "version_type" in changes and changes["version_type"] not in {"published", "accepted", "preprint", "unknown"}:
            raise ValueError("Invalid document version type.")
        with self.connect() as db:
            row = db.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone()
            if not row:
                raise ValueError(f"Unknown document: {identifier}")
            if row["revision"] != expected_revision:
                raise ValueError(f"revision_conflict: current revision is {row['revision']}")
            values = dict(changes)
            if "metadata" in values:
                metadata = values["metadata"]
                if not isinstance(metadata, dict) or strip_organization_fields(metadata) != metadata:
                    raise ValueError("Metadata must be an object without organization fields.")
                previous = json.loads(row["metadata"])
                if any(metadata.get(key) != previous.get(key) for key in ("id", "file_path", "source_path")):
                    raise ValueError("Document identity and file paths are managed by the application.")
                values["metadata"] = encode(metadata)
            if "doi" in values:
                values["doi"] = doi_key(values["doi"])
            if "title" in values:
                values["title_key"] = title_key(values["title"])
            for key in ("authors",):
                if key in values:
                    values[key] = encode(values[key])
            assignments = ",".join(f"{key}=?" for key in values)
            cursor = db.execute(f"UPDATE documents SET {assignments},revision=revision+1,updated_at=? WHERE id=? AND revision=?", [*values.values(), now(), identifier, expected_revision])
            if cursor.rowcount != 1:
                raise ValueError("revision_conflict: the record was modified by another connection")
            self._index(db, identifier)
            self._change(db, identifier, "update", {"before": {key: json.loads(row[key]) if key == "metadata" else row[key] for key in changes}, "after": changes})
        return self.get(identifier, include_analysis=False)

    def save_analysis(self, identifier, analysis, expected_revision):
        if not isinstance(analysis, dict):
            raise ValueError("Analysis must be a JSON object.")
        if not isinstance(analysis.get("author"), str) or not analysis["author"].strip():
            raise ValueError("Analysis must include a non-empty author.")
        if not isinstance(analysis.get("summary"), str) or not analysis["summary"].strip():
            raise ValueError("Analysis must include a non-empty summary.")
        for field in ("sections", "details"):
            value = analysis.get(field)
            if value is not None and (not isinstance(value, list) or any(not isinstance(item, dict) for item in value)):
                raise ValueError(f"Analysis {field} must be a list of objects.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone()
            if not row or row["revision"] != expected_revision:
                raise ValueError("revision_conflict or unknown document")
            fingerprint = self._document_fingerprint(db, row)
            existing = db.execute(
                "SELECT id,content FROM analyses WHERE document_id=? AND author=? AND origin!='shared' ORDER BY updated_at DESC,id DESC LIMIT 1",
                (identifier, analysis["author"]),
            ).fetchone()
            if existing:
                previous = json.loads(existing["content"])
                analysis_id = existing["id"]
                created = False
                db.execute("UPDATE analyses SET content=?,source_fingerprint=?,updated_at=? WHERE id=?",
                           (encode(analysis), fingerprint, now(), analysis_id))
            else:
                previous = {}
                analysis_id = self._insert_analysis(db, identifier, analysis, "local", fingerprint)
                created = True
            cursor = db.execute("UPDATE documents SET revision=revision+1,updated_at=? WHERE id=? AND revision=?",
                                (now(), identifier, expected_revision))
            if cursor.rowcount != 1:
                raise ValueError("revision_conflict or unknown document")
            self._index(db, identifier)
            self._change(db, identifier, "analysis", {"author": analysis["author"], "analysis_id": analysis_id, "previous_analysis": previous})
        return {"id": identifier, "revision": expected_revision + 1, "analysis_id": analysis_id, "created": created}

    def duplicates(self):
        with self.connect() as db:
            rows = db.execute("SELECT id,title,authors,doi,venue,year,version_type,title_key,metadata FROM documents WHERE status='active' ORDER BY title,id").fetchall()
        groups = {}
        for row in rows:
            translated = json.loads(row["metadata"]).get("title_en", "")
            candidate = {key: value for key, value in dict(row).items() if key != "metadata"}
            candidate["authors"] = json.loads(row["authors"])
            for kind, key in (("title", row["title_key"]), ("title", title_key(translated)), ("doi", row["doi"])):
                if key:
                    members = groups.setdefault((kind, key), {})
                    members[row["id"]] = candidate
        seen, results = set(), []
        for (kind, key), members in groups.items():
            records = list(members.values())
            ids = tuple(sorted(record["id"] for record in records))
            if len(ids) > 1 and ids not in seen:
                seen.add(ids)
                results.append({"match": kind, "value": key, "documents": records})
        return results

    def trash(self, identifier, reason, canonical_id=None):
        if not reason.strip():
            raise ValueError("A cleanup reason is required.")
        if canonical_id == identifier:
            raise ValueError("A document cannot supersede itself.")
        with self.connect() as db:
            row = db.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone()
            if not row:
                raise ValueError(f"Unknown document: {identifier}")
            if canonical_id and not db.execute("SELECT 1 FROM documents WHERE id=? AND status='active'", (canonical_id,)).fetchone():
                raise ValueError("The retained document must exist in the active library.")
            db.execute("UPDATE documents SET status='trashed',canonical_id=?,revision=revision+1,updated_at=? WHERE id=?", (canonical_id, now(), identifier))
            self._change(db, identifier, "trash", {"reason": reason, "retained_document": canonical_id})
        return {"id": identifier, "status": "trashed", "canonical_id": canonical_id, "recoverable": True}

    def restore(self, identifier):
        with self.connect() as db:
            cursor = db.execute("UPDATE documents SET status='active',canonical_id=NULL,revision=revision+1,updated_at=? WHERE id=?", (now(), identifier))
            if not cursor.rowcount:
                raise ValueError(f"Unknown document: {identifier}")
            self._change(db, identifier, "restore", {})
        return {"id": identifier, "status": "active"}

    def trash_many(self, identifiers, reason, canonical_id=None):
        if not reason.strip():
            raise ValueError("A cleanup reason is required.")
        identifiers = list(dict.fromkeys(identifiers))
        if canonical_id is not None and len(identifiers) != 1:
            raise ValueError("A retained document can only be supplied with one identifier.")
        results, errors = [], []
        for identifier in identifiers:
            try:
                results.append(self.trash(identifier, reason, canonical_id))
            except (OSError, ValueError) as error:
                errors.append({"id": identifier, "error": str(error)})
        if len(identifiers) == 1 and errors:
            raise ValueError(errors[0]["error"])
        response = {"trashed": len(results), "results": results, "errors": errors}
        if len(results) == 1 and not errors:
            response.update(results[0])
        return response

    def restore_many(self, identifiers):
        identifiers = list(dict.fromkeys(identifiers))
        results, errors = [], []
        for identifier in identifiers:
            try:
                results.append(self.restore(identifier))
            except (OSError, ValueError) as error:
                errors.append({"id": identifier, "error": str(error)})
        if len(identifiers) == 1 and errors:
            raise ValueError(errors[0]["error"])
        response = {"restored": len(results), "results": results, "errors": errors}
        if len(results) == 1 and not errors:
            response.update(results[0])
        return response

    def replace_document(self, identifier, replacement_id, expected_revision):
        if identifier == replacement_id:
            raise ValueError("Choose a different replacement document.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT revision,status FROM documents WHERE id=?", (identifier,)).fetchone()
            new = db.execute("SELECT status FROM documents WHERE id=?", (replacement_id,)).fetchone()
            if not old or not new or old["status"] != "active" or new["status"] != "active":
                raise ValueError("Both versions must be active documents.")
            if old["revision"] != expected_revision:
                raise ValueError("revision_conflict: refresh before replacing the document")
            db.execute("UPDATE documents SET status='trashed',canonical_id=?,revision=revision+1,updated_at=? WHERE id=?",
                       (replacement_id, now(), identifier))
            db.execute("UPDATE documents SET canonical_id=?,revision=revision+1,updated_at=? WHERE canonical_id=?",
                       (replacement_id, now(), identifier))
            self._change(db, identifier, "replace", {"retained_document": replacement_id,
                "reason": "Replaced by another document version; original pages and analysis retained"})
        return {"id": identifier, "replacement_id": replacement_id, "status": "trashed"}

    def delete_documents(self, identifiers, confirm_permanent=False):
        if confirm_permanent is not True:
            raise ValueError("Permanent deletion requires confirm_permanent=true.")
        if not isinstance(identifiers, list) or any(not isinstance(item, str) for item in identifiers):
            raise ValueError("Provide a list of document identifiers.")
        identifiers = list(dict.fromkeys(identifiers))
        moved = []
        staging = Path(tempfile.mkdtemp(prefix="delete-", dir=self.root))
        try:
            with self.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                for identifier in identifiers:
                    row = db.execute("SELECT status,file_path FROM documents WHERE id=?", (identifier,)).fetchone()
                    if not row or row["status"] != "trashed":
                        raise ValueError("Only documents currently in trash can be permanently deleted.")
                    if row["file_path"]:
                        path = (self.root / row["file_path"]).resolve()
                        if not path.is_relative_to((self.root / "papers").resolve()):
                            raise ValueError("Managed document file is outside the paper directory.")
                        if path.exists():
                            if not path.is_file():
                                raise ValueError("Managed document path is not a file.")
                            target = Path(staging) / str(len(moved))
                            path.rename(target)
                            moved.append((path, target))
                for identifier in identifiers:
                    db.execute("UPDATE documents SET canonical_id=NULL,revision=revision+1,updated_at=? WHERE canonical_id=?", (now(), identifier))
                    for table in ("pages", "metadata_fts", "page_fts", "analysis_fts", "analyses", "changes"):
                        db.execute(f"DELETE FROM {table} WHERE document_id=?", (identifier,))
                    db.execute("DELETE FROM documents WHERE id=?", (identifier,))
        except BaseException:
            for path, target in reversed(moved):
                target.rename(path)
            staging.rmdir()
            raise
        for path, target in moved:
            target.unlink()
        staging.rmdir()
        return {"deleted": len(identifiers), "document_ids": identifiers}

    def empty_trash(self, confirm_permanent=False):
        with self.connect() as db:
            identifiers = [row[0] for row in db.execute("SELECT id FROM documents WHERE status='trashed'")]
        return self.delete_documents(identifiers, confirm_permanent)

    def history(self, identifier):
        with self.connect() as db:
            return [dict(row) | {"detail": json.loads(row["detail"])} for row in db.execute("SELECT * FROM changes WHERE document_id=? ORDER BY id DESC", (identifier,))]

    def export_bibtex(self, identifiers):
        entries = []
        def escape(value):
            return str(value).replace("\\", "\\textbackslash{} ").replace("{", "\\{").replace("}", "\\}").replace("&", "\\&").replace("%", "\\%")
        for identifier in identifiers:
            record = self.get(identifier, include_analysis=False)
            fields = {"title": record["title"], "author": " and ".join(record["authors"]), "year": record["year"], "doi": record["doi"], "journal": record["venue"]}
            body = ",\n".join(f"  {key} = {{{escape(value)}}}" for key, value in fields.items() if value)
            entries.append(f"@article{{{identifier},\n{body}\n}}")
        return "\n\n".join(entries) + "\n"

    def export_bundle(self, identifiers, output):
        from .sharing import export_bundle
        return export_bundle(self, identifiers, output)

    def inspect_bundle(self, path):
        from .sharing import inspect_bundle
        return inspect_bundle(self, path)

    def import_bundle(self, path, resolutions=None):
        from .sharing import import_bundle
        return import_bundle(self, path, resolutions)
