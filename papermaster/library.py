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


def content_digest(content):
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def check_source(content, source, fingerprint):
    if source != fingerprint or (content.get("pdf_sha256") and content["pdf_sha256"] != fingerprint):
        raise ValueError("Analysis source differs from the document PDF.")


def open_pdf(data):
    import pymupdf
    try:
        return pymupdf.open(data) if isinstance(data, Path) else pymupdf.open(stream=data)
    except RuntimeError:
        # Release the parser traceback and its Windows file handle before cleanup.
        pass
    raise ValueError("Cannot read PDF. Check the file or obtain another copy.")


def extract_pdf(data):
    with open_pdf(data) as pdf:
        if pdf.needs_pass:
            raise ValueError("Provide an unlocked PDF.")
        if not pdf.is_pdf or not pdf.page_count:
            raise ValueError("Choose a PDF with at least one page.")
        try:
            return [page.get_text(sort=True) for page in pdf], (pdf.metadata.get("title") or "").strip()
        except RuntimeError as error:
            raise ValueError("Cannot read PDF. Check the file or obtain another copy.") from error


def validate_fields(fields):
    for name in ("title", "doi", "venue", "abstract", "version_type"):
        if name in fields and not isinstance(fields[name], str):
            raise ValueError(f"{name} must be a string.")
    if "title" in fields and not fields["title"].strip():
        raise ValueError("A document title is required.")
    for name in ("authors", "source_urls"):
        if name in fields and (not isinstance(fields[name], list) or any(not isinstance(x, str) for x in fields[name])):
            raise ValueError(f"{name} must be a list of strings.")
    year = fields.get("year")
    if year is not None and (type(year) is not int or not 1 <= year <= 9999):
        raise ValueError("Year must be an integer from 1 to 9999.")
    if fields.get("version_type", "unknown") not in {"published", "accepted", "preprint", "unknown"}:
        raise ValueError("Invalid document version type.")


def encode(value):
    return json.dumps(value, ensure_ascii=False)


def normalize(value):
    return unicodedata.normalize("NFKC", value).casefold()


def title_key(value):
    return "".join(c for c in normalize(value) if c.isalnum())


WORDS = re.compile(r"[\u3400-\u9fff]+|[a-z0-9]+")


def tokens(value):
    words = WORDS.findall(normalize(value))
    if value.isascii():
        return " ".join(words)
    parts = []
    for word in words:
        if not word.isascii() and len(word) > 1:
            parts.extend(word[i:i + 2] for i in range(len(word) - 1))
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


def metadata_text(record):
    metadata = record["metadata"]
    source = metadata.get("doi_source")
    related = metadata.get("doi") if isinstance(source, dict) and source.get("relation") == "related_version" else ""
    return " ".join([record["title"], record["id"], *record["authors"], record["doi"],
                     record["venue"], record["abstract"], related if isinstance(related, str) else ""])


ANALYSIS_TEXT_FIELDS = {"summary", "explanation", "support", "question", "claim", "conditions", "evidence", "quote", "locator"}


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


RECORD_FIELDS = (
    "id", "title", "authors", "year", "doi", "venue", "abstract", "metadata", "file_path", "source_path",
    "file_sha256", "title_key", "version_type", "status", "canonical_id", "revision", "created_at", "updated_at",
    "page_count", "analysis_count",
)
LIST_FIELDS = ("id", "title", "authors", "year", "venue", "doi", "version_type", "revision")
SEARCH_COLUMNS = ("title", "authors", "doi", "venue", "abstract")
MATCH_FIELDS = ("page", "analysis_id", "analysis_author", "score", "match_source", "snippet")
SEARCH_FIELDS = ("id", "title", "authors", "year", "venue", "revision", *MATCH_FIELDS)
FINDINGS_FORMAT = "scientific-explanation-v2"
FORMAT_MATCH = f"a.format='{FINDINGS_FORMAT}'"
CURRENT_FINDINGS = f"""a.document_id=d.id AND d.file_sha256!=''
    AND a.source_fingerprint=d.file_sha256 AND {FORMAT_MATCH}"""


def select_fields(fields, defaults, ids_only=False, extra=()):
    if ids_only:
        if fields is not None:
            raise ValueError("Choose either --ids-only or --fields.")
        return ("id",)
    if fields is None:
        return defaults
    if isinstance(fields, str):
        fields = [name.strip() for name in fields.split(",")]
    if not fields or any(not isinstance(name, str) or not name for name in fields):
        raise ValueError("Provide comma-separated field names.")
    allowed = RECORD_FIELDS + extra
    for name in fields:
        if name not in allowed:
            raise ValueError(f"Unknown field: {name}. Available fields: {', '.join(allowed)}.")
    return tuple(dict.fromkeys(("id", *fields)))


def record_columns(fields):
    counts = {"page_count": "(SELECT count(*) FROM pages WHERE document_id=d.id) AS page_count",
              "analysis_count": f"(SELECT count(*) FROM analyses a WHERE {CURRENT_FINDINGS}) AS analysis_count"}
    return ",".join(counts.get(name, f"d.{name}") for name in fields if name in RECORD_FIELDS)


def document_filter(status, recent, without_analysis):
    condition, params = "d.status=?", [status]
    if recent is not None:
        if type(recent) is not int or recent < 1:
            raise ValueError("Recent imports require a positive number of days.")
        condition += " AND julianday(d.created_at) >= julianday(?) - ?"
        params.extend([now(), recent])
    if without_analysis:
        condition += f" AND NOT EXISTS (SELECT 1 FROM analyses a WHERE {CURRENT_FINDINGS})"
    return condition, params


class Library:
    def __init__(self, root=None, *, read_only=False):
        self._session = None
        self.root = Path(root or os.environ.get("PAPERMASTER_LIBRARY") or Path.home() / "PaperMasterLibrary").resolve()
        self.database = self.root / "library.sqlite3"
        self.read_only = read_only
        if self.database.is_file() and self.database.stat().st_size:
            with self.connect() as db:
                version = db.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()
                if not version or version[0] != "4":
                    raise ValueError("Open a PaperMaster library with schema 4 or choose a new directory with --library.")
                has_format = "SELECT 1 FROM pragma_table_info('analyses') WHERE name='format'"
                if not db.execute(has_format).fetchone():
                    if read_only:
                        raise ValueError("Run library status once to initialize the analysis format column.")
                    db.execute("BEGIN IMMEDIATE")
                    if not db.execute(has_format).fetchone():
                        db.execute("ALTER TABLE analyses ADD COLUMN format TEXT NOT NULL DEFAULT ''")
            return
        if read_only:
            raise ValueError(f"Library database not found: {self.database}")
        self.root.mkdir(parents=True, exist_ok=True)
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
                    author TEXT NOT NULL DEFAULT '', format TEXT NOT NULL DEFAULT '', content TEXT NOT NULL,
                    source_fingerprint TEXT NOT NULL DEFAULT '',
                    origin TEXT NOT NULL CHECK (origin IN ('local', 'shared')),
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS analyses_document_author ON analyses(document_id, author);
                CREATE TABLE IF NOT EXISTS changes (
                    id INTEGER PRIMARY KEY, document_id TEXT, action TEXT, detail TEXT, created_at TEXT
                );
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS documents_title_key ON documents(title_key);
                CREATE INDEX IF NOT EXISTS documents_doi ON documents(doi);
                CREATE INDEX IF NOT EXISTS documents_catalog ON documents(status, length(id), id);
                CREATE INDEX IF NOT EXISTS documents_source ON documents(source_path) WHERE source_path!='';
                CREATE INDEX IF NOT EXISTS documents_file_sha256 ON documents(file_sha256) WHERE file_sha256!='';
                INSERT OR IGNORE INTO settings VALUES ('schema_version','4');
            """)

    @contextmanager
    def session(self):
        """Reuse a connection for sequential desktop requests, never a transaction."""
        with self.connect() as db:
            self._session = db
            try:
                yield
            finally:
                self._session = None

    @contextmanager
    def connect(self):
        if self._session is not None and not self._session.in_transaction:
            with self._session as db:
                yield db
            return
        if self.read_only:
            db = sqlite3.connect(self.database.as_uri() + "?mode=ro", uri=True, timeout=30)
        else:
            db = sqlite3.connect(self.database, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if not self.read_only:
            db.execute("PRAGMA journal_mode=WAL")
        try:
            with db:
                yield db
        finally:
            db.close()

    def _record(self, row):
        result = dict(row)
        for field in ("authors", "metadata"):
            if field in result:
                result[field] = json.loads(result[field])
        if result.get("file_path"):
            result["file_path"] = str(self.root / result["file_path"])
        return result

    def _records(self, db, identifiers, fields, include_analysis=False):
        if not identifiers:
            return {}
        columns = record_columns(fields)
        if len(identifiers) > 900:
            records = {}
            for start in range(0, len(identifiers), 900):
                records.update(self._records(db, identifiers[start:start + 900], fields, include_analysis))
            return records
        placeholders = ",".join("?" for _ in identifiers)
        rows = db.execute(f"SELECT {columns} FROM documents d WHERE d.id IN ({placeholders})", identifiers)
        records = {row["id"]: self._record(row) for row in rows}
        if include_analysis:
            for record in records.values():
                record["analyses"] = []
            rows = db.execute(f"""SELECT document_id,id,author,content,source_fingerprint,origin,created_at,updated_at
                FROM analyses a WHERE document_id IN ({placeholders}) AND {FORMAT_MATCH}
                ORDER BY document_id,origin,updated_at DESC,id DESC""",
                identifiers)
            for row in rows:
                analysis = dict(row)
                record = records[analysis.pop("document_id")]
                analysis["content"] = json.loads(analysis["content"])
                record["analyses"].append(analysis)
        return records

    def _insert_analysis(self, db, document_id, content, origin, source_fingerprint="", created_at=None, updated_at=None):
        timestamp = created_at or now()
        cursor = db.execute(
            """INSERT INTO analyses(document_id,author,format,content,source_fingerprint,origin,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (document_id, content["author"], content["format"], encode(content), source_fingerprint,
             origin, timestamp, updated_at or timestamp),
        )
        return cursor.lastrowid

    def _document_fingerprint(self, row):
        if not row["file_path"]:
            return ""
        if not row["file_sha256"]:
            raise ValueError(f"Check the managed source for document {row['id']}.")
        path = self.root / row["file_path"]
        if not path.is_file() or file_sha256(path) != row["file_sha256"]:
            raise ValueError(f"Restore the original PDF for document {row['id']}.")
        return row["file_sha256"]

    def _index(self, db, identifier, *, fresh=False):
        row = db.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone()
        record = self._record(row)
        analyses = db.execute(f"SELECT id,content FROM analyses a WHERE document_id=? AND {FORMAT_MATCH}", (identifier,)).fetchall()
        if not fresh:
            db.execute("DELETE FROM metadata_fts WHERE document_id=?", (identifier,))
            db.execute("DELETE FROM analysis_fts WHERE document_id=?", (identifier,))
        text = metadata_text(record)
        db.execute("INSERT INTO metadata_fts VALUES (?,?)", (identifier, tokens(text)))
        for analysis in analyses:
            analysis_content = analysis_text(json.loads(analysis["content"]))
            if analysis_content:
                db.execute("INSERT INTO analysis_fts VALUES (?,?,?)", (identifier, analysis["id"], tokens(analysis_content)))
        return len(analyses)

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
                try:
                    analyses += self._index(db, row["id"], fresh=True)
                    page_rows = db.execute("SELECT number,text FROM pages WHERE document_id=? ORDER BY number", (row["id"],))
                    pages += db.executemany("INSERT INTO page_fts VALUES (?,?,?)",
                        ((row["id"], number, tokens(text)) for number, text in page_rows)).rowcount
                except (ValueError, TypeError, AttributeError, sqlite3.Error) as error:
                    raise ValueError(f"Reindex failed for document {row['id']}: {error}") from error
        return {"documents": len(rows), "pages": pages, "analyses": analyses}

    def reserve_identifier(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM settings WHERE key='document_counter'").fetchone()
            number = int(row[0]) + 1 if row else 1
            db.execute("INSERT OR REPLACE INTO settings VALUES ('document_counter',?)", (str(number),))
        return f"{number:04d}"

    def get_many(self, identifiers, include_analysis=False, fields=None):
        selected = select_fields(fields, RECORD_FIELDS)
        with self.connect() as db:
            db.execute("BEGIN")
            records = self._records(db, list(dict.fromkeys(identifiers)), selected, include_analysis)
        return {"results": [records[key] for key in identifiers if key in records],
                "errors": [{"id": key, "error": "Unknown document"} for key in identifiers if key not in records]}

    def get(self, identifier, include_analysis=True, fields=None):
        batch = self.get_many([identifier], include_analysis, fields)
        if batch["errors"]:
            raise ValueError(f"Unknown document: {identifier}")
        return batch["results"][0]

    def stats(self):
        with self.connect() as db:
            counts = db.execute(f"""SELECT
                count(*) FILTER (WHERE status='active') AS active_documents,
                count(*) FILTER (WHERE status='trashed') AS trashed_documents,
                coalesce(sum((SELECT count(*) FROM pages WHERE document_id=d.id))
                    FILTER (WHERE status='active'), 0) AS pages,
                count(*) FILTER (WHERE status='active' AND EXISTS
                    (SELECT 1 FROM analyses a WHERE {CURRENT_FINDINGS})) AS analyzed_documents,
                coalesce(sum((SELECT count(*) FROM analyses a WHERE {CURRENT_FINDINGS}))
                    FILTER (WHERE status='active'), 0) AS analyses
                FROM documents d""").fetchone()
            return {"library": str(self.root), **counts}

    def list(self, status="active", limit=100, offset=0, *, fields=None, ids_only=False,
             recent=None, without_analysis=False):
        selected = select_fields(fields, LIST_FIELDS, ids_only)
        condition, params = document_filter(status, recent, without_analysis)
        limit = max(1, min(int(limit), 2000))
        if offset < 0:
            raise ValueError("Offset must be nonnegative.")
        order = "julianday(d.created_at) DESC,length(d.id) DESC,d.id DESC" if recent else "length(d.id),d.id"
        with self.connect() as db:
            db.execute("BEGIN")
            total = db.execute(f"SELECT count(*) FROM documents d WHERE {condition}", params).fetchone()[0]
            rows = db.execute(f"""SELECT {record_columns(selected)} FROM documents d
                WHERE {condition} ORDER BY {order} LIMIT ? OFFSET ?""", [*params, limit, offset])
            results = [row["id"] if ids_only else self._record(row) for row in rows]
        return {"total": total, "results": results, "next_offset": offset + limit if offset + limit < total else None}

    def retrieve(self, query, **options):
        from .retrieval import retrieve
        return retrieve(self, query, **options)

    def search(self, query="", scope="all", limit=30, offset=0, *, fields=None, ids_only=False,
               recent=None, without_analysis=False, phrase=False, field=None, status="active"):
        if not query:
            return self.list(status, limit, offset, fields=fields, ids_only=ids_only, recent=recent,
                             without_analysis=without_analysis)
        selected = select_fields(fields, SEARCH_FIELDS, ids_only, MATCH_FIELDS + ("evidence_id",))
        if field is not None and field not in SEARCH_COLUMNS:
            raise ValueError("Search field must be title, authors, doi, venue, or abstract.")
        condition, params = document_filter(status, recent, without_analysis)
        if offset < 0:
            raise ValueError("Offset must be nonnegative.")
        if scope not in {"all", "metadata", "fulltext", "analysis"}:
            raise ValueError("Scope must be all, metadata, fulltext, or analysis.")
        needle = tokens(query)
        if not needle:
            return {"query": query, "scope": scope, "total": 0, "results": [], "next_offset": None}
        with self.connect() as db:
            db.execute("BEGIN")
            expression = f'"{needle}"' if phrase else " AND ".join(f'"{word}"' for word in needle.split())
            tables = {"metadata": "metadata_fts", "fulltext": "page_fts", "analysis": "analysis_fts"}
            limit = max(1, min(int(limit), 2000 if ids_only else 200))
            sources, arguments = [], []
            priority = {"metadata": 0, "fulltext": 1, "analysis": 1}
            eligible = ""
            if field:
                eligible = f"""eligible AS MATERIALIZED (SELECT d.id FROM metadata_fts f
                    JOIN documents d ON d.id=f.document_id WHERE metadata_fts MATCH ? AND field_matches(d.{field})),"""
                arguments.append(expression)
                condition += " AND d.id IN (SELECT id FROM eligible)"
            for kind, table in tables.items():
                if scope not in {"all", kind}:
                    continue
                page = "CAST(f.number AS INTEGER)" if kind == "fulltext" else "NULL"
                analysis = "f.analysis_id" if kind == "analysis" else "NULL"
                current = f"JOIN analyses a ON a.id=f.analysis_id AND {CURRENT_FINDINGS}" if kind == "analysis" else ""
                sources.append(f"""SELECT d.id, '{kind}' AS match_source, {page} AS page, {analysis} AS analysis_id,
                    bm25({table}) AS score, {priority[kind]} AS priority
                    FROM {table} f JOIN documents d ON d.id=f.document_id {current} WHERE {table} MATCH ? AND {condition}""")
                arguments.extend([expression, *params])
                if kind == "metadata" and scope == "all":
                    eligible += f"bibliography AS MATERIALIZED ({sources[0]}),"
                    sources[0] = "SELECT * FROM bibliography"
                    if field:
                        break
                    condition += """ AND (SELECT count(*) FROM bibliography) < (SELECT count(*) FROM documents)
                        AND f.document_id NOT IN (SELECT id FROM bibliography)"""
            if field:
                words = set(needle.split())

                def field_matches(value):
                    values = json.loads(value) if field == "authors" else [value]
                    if phrase:
                        return any(f" {needle} " in f" {tokens(text)} " for text in values)
                    return words.issubset(tokens(" ".join(values)).split())

                db.create_function("field_matches", 1, field_matches)
            analysis_fields = [name for name, key in (("author", "analysis_author"), ("content", "snippet")) if key in selected]
            extra = "".join(f",a.{name}" for name in analysis_fields)
            join = "LEFT JOIN analyses a ON a.id=hits.analysis_id" if analysis_fields else ""
            rows = db.execute(f"""WITH {eligible} matches AS MATERIALIZED ({" UNION ALL ".join(sources)}),
                ranked AS (SELECT *,row_number() OVER (PARTITION BY id
                    ORDER BY priority,score,analysis_id,page) AS rank FROM matches),
                best AS MATERIALIZED (SELECT * FROM ranked WHERE rank=1)
                SELECT total, hits.*{extra} FROM (SELECT count(*) AS total FROM best)
                LEFT JOIN (SELECT * FROM best ORDER BY priority,score,id LIMIT ? OFFSET ?) hits ON 1
                {join} ORDER BY hits.priority,hits.score,hits.id""", [*arguments, limit, offset]).fetchall()
            total = rows[0]["total"]
            hits = [row for row in rows if row["id"] is not None]
            identifiers = [row["id"] for row in hits]
            results = identifiers
            if not ids_only:
                results = self._search_results(db, hits, identifiers, selected, query.split())
        return {"query": query, "scope": scope, "total": total,
                "results": results, "next_offset": offset + limit if offset + limit < total else None}

    def _search_results(self, db, hits, identifiers, fields, terms):
        records = self._records(db, identifiers, fields) if any(name in RECORD_FIELDS[1:] for name in fields) else {}
        results = []
        for hit in hits:
            identifier, kind = hit["id"], hit["match_source"]
            item = records.get(identifier, {"id": identifier})
            for name in ("match_source", "score", "page"):
                if name in fields:
                    item[name] = hit[name]
            if "evidence_id" in fields and hit["page"] is not None:
                item["evidence_id"] = f"{identifier}:page:{hit['page']}"
            if kind == "analysis":
                if "analysis_id" in fields:
                    item["analysis_id"] = hit["analysis_id"]
                if "analysis_author" in fields:
                    item["analysis_author"] = hit["author"]
            if "snippet" in fields:
                if kind == "analysis":
                    text = analysis_text(json.loads(hit["content"]))
                elif kind == "fulltext":
                    text = db.execute("SELECT text FROM pages WHERE document_id=? AND number=?", (identifier, hit["page"])).fetchone()[0]
                else:
                    source = db.execute("SELECT id,title,authors,doi,venue,abstract,metadata FROM documents WHERE id=?",
                                        (identifier,)).fetchone()
                    text = metadata_text(self._record(source))
                item["snippet"] = matching_snippet(text, terms)
            results.append(item)
        return results

    def read(self, identifier, first=1, last=None):
        last = first if last is None else last
        if first < 1 or last < first or last - first >= 20:
            raise ValueError("Read between 1 and 20 consecutive physical pages.")
        with self.connect() as db:
            db.execute("BEGIN")
            document = self._records(db, [identifier], ("id", "title", "file_path", "page_count")).get(identifier)
            if document is None:
                raise ValueError(f"Unknown document: {identifier}")
            if last > document["page_count"]:
                raise ValueError(f"Document has {document['page_count']} extracted pages.")
            if document["file_path"]:
                source = db.execute("SELECT id,file_path,file_sha256 FROM documents WHERE id=?", (identifier,)).fetchone()
                self._document_fingerprint(source)
                with open_pdf(self.root / source["file_path"]) as pdf:
                    rows = [{"number": number, "text": pdf[number - 1].get_text(sort=False), "text_source": "file_order"}
                            for number in range(first, last + 1)]
                for page in db.execute("""SELECT number,text,text_source FROM pages WHERE document_id=?
                        AND number BETWEEN ? AND ? AND text_source != 'embedded_text'""", (identifier, first, last)):
                    rows[page["number"] - first]["supplement"] = dict(page)
            else:
                rows = db.execute("SELECT number,text,text_source FROM pages WHERE document_id=? AND number BETWEEN ? AND ? ORDER BY number", (identifier, first, last)).fetchall()
        return {"id": identifier, "title": document["title"], "file_path": document["file_path"],
                "pages": [dict(row) | {"evidence_id": f"{identifier}:page:{row['number']}", "low_text": len(row["text"].strip()) < 80} for row in rows]}

    def _existing_pdf(self, db, fingerprint):
        row = db.execute("""SELECT id,status,file_path,file_sha256 FROM documents
            WHERE file_sha256!='' AND file_sha256=? ORDER BY status='active' DESC,id LIMIT 1""",
                         (fingerprint,)).fetchone()
        if row:
            self._document_fingerprint(row)
            return {"id": row["id"], "created": False, "status": row["status"]}

    def add(self, record, pages=(), analyses=(), metadata=None, file_sha256="", analysis_origin="local"):
        record = strip_organization_fields(record)
        snapshot = strip_organization_fields(metadata) if metadata is not None else record
        identifier = record.get("id") or self.reserve_identifier()
        title = str(record.get("title", "")).strip()
        if not title:
            raise ValueError("A document title is required.")
        fingerprint = file_sha256 or record.get("file_sha256", "")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if fingerprint:
                existing = self._existing_pdf(db, fingerprint)
                if existing:
                    return existing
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
            if analyses:
                from .findings import check_analyses
                check_analyses(self.root / record["file_path"], identifier, fingerprint, analyses)
            for analysis in analyses:
                self._insert_analysis(db, identifier, analysis, analysis_origin, fingerprint)
            self._index(db, identifier, fresh=True)
            self._change(db, identifier, "import", {"source": record.get("source_path", "")})
        return {"id": identifier, "created": True}

    def import_pdf(self, path, metadata=None):
        if metadata is not None and not isinstance(metadata, dict):
            raise ValueError("Import metadata must be a JSON object.")
        record = dict(metadata or {})
        allowed = {"title", "authors", "year", "doi", "venue", "abstract", "version_type", "source_urls", "metadata_evidence"}
        unsupported = set(record) - allowed
        if unsupported:
            raise ValueError(f"Unsupported import metadata fields: {', '.join(sorted(unsupported))}.")
        validate_fields(record)
        source = Path(path).resolve(strict=True)
        if source.suffix.lower() != ".pdf":
            raise ValueError("Choose a PDF document.")
        papers = self.root / "papers"
        papers.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=papers) as staging:
            staged = Path(staging) / "source.pdf"
            digest = hashlib.sha256()
            with source.open("rb") as incoming, staged.open("xb") as outgoing:
                for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
                    digest.update(chunk)
                    outgoing.write(chunk)
            if source.stat().st_size != staged.stat().st_size:
                raise OSError("The imported file size differs from the source file.")
            fingerprint = digest.hexdigest()
            with self.connect() as db:
                existing = self._existing_pdf(db, fingerprint)
                if existing:
                    return existing
                previous = db.execute("""SELECT id FROM documents WHERE source_path=? AND status='active'
                    ORDER BY length(id) DESC,id DESC LIMIT 1""", (str(source),)).fetchone()
            pages, title = extract_pdf(staged)
            record.setdefault("title", title or source.stem)
            identifier = self.reserve_identifier()
            target = papers / f"{identifier}.pdf"
            if target.exists():
                raise ValueError("The document identifier already has a managed file.")
            record.update(id=identifier, sha256=fingerprint, file_path=str(target.relative_to(self.root)), source_path=str(source))
            staged.rename(target)
            result = None
            try:
                result = self.add(record, pages, file_sha256=fingerprint)
            finally:
                if not result or not result["created"]:
                    target.unlink(missing_ok=True)
            if previous:
                result["previous_id"] = previous["id"]
            return result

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
            except (OSError, ValueError, sqlite3.Error) as error:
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
        if not isinstance(changes, dict) or not changes or set(changes) - allowed:
            raise ValueError("Provide bibliographic fields, version_type, or metadata.")
        validate_fields(changes)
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

    def analysis_plan(self, limit=20, output=None, identifiers=()):
        from .batches import analysis_plan
        return analysis_plan(self, limit, output, identifiers)

    def import_analyses(self, folder, apply=False, identifiers=None):
        from .batches import import_analyses
        return import_analyses(self, folder, apply, identifiers)

    def save_analysis(self, identifier, analysis, expected_revision, *, preview=False, review=None):
        with self.connect() as db:
            db.execute("BEGIN" if preview else "BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone()
            if not row or row["status"] != "active" or not row["file_path"]:
                raise ValueError("Choose an active paper with a managed PDF.")
            if row["revision"] != expected_revision:
                raise ValueError(f"revision_conflict: current revision is {row['revision']}")
            fingerprint = self._document_fingerprint(row)
            from .findings import check_analyses
            if isinstance(analysis, dict) and "assessment" in analysis:
                analysis = {key: value for key, value in analysis.items() if key != "assessment"}
            pages = check_analyses(self.root / row["file_path"], identifier, fingerprint, [analysis])
            result = {"id": identifier, "revision": expected_revision}
            if review is not None:
                from .reviews import evaluate
                result["review"] = evaluate(identifier, analysis, review, pages, report=True)
                if result["review"]["status"] != "supported":
                    return result
                analysis = {**analysis, "assessment": {"reviewer": review["reviewer"],
                                                       "questions": [q["question"] for q in review["questions"]]}}
            if preview:
                return result
            existing = db.execute(
                "SELECT id,content FROM analyses WHERE document_id=? AND author=? AND origin='local'",
                (identifier, analysis["author"]),
            ).fetchone()
            if existing:
                previous = json.loads(existing["content"])
                analysis_id = existing["id"]
                created = False
                db.execute("UPDATE analyses SET content=?,format=?,source_fingerprint=?,updated_at=? WHERE id=?",
                           (encode(analysis), analysis["format"], fingerprint, now(), analysis_id))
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
        return {**result, "revision": expected_revision + 1, "analysis_id": analysis_id, "created": created}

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
            except (OSError, ValueError, sqlite3.Error) as error:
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
            except (OSError, ValueError, sqlite3.Error) as error:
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
                "reason": "Replaced by another document version."})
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
        escapes = str.maketrans({c: "\\" + c for c in "{}&%$#_"} |
                                {"\\": r"\textbackslash{}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"})
        batch = self.get_many(identifiers, fields="title,authors,year,doi,venue")
        if batch["errors"]:
            raise ValueError(f"Unknown document: {batch['errors'][0]['id']}")
        for record in batch["results"]:
            identifier = record["id"]
            fields = {"title": record["title"], "author": " and ".join(record["authors"]), "year": record["year"], "doi": record["doi"], "journal": record["venue"]}
            body = ",\n".join(f"  {key} = {{{str(value).translate(escapes)}}}" for key, value in fields.items() if value)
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
