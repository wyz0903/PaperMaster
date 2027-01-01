"""Derived passage index for active records and original physical pages."""
from contextlib import closing, nullcontext
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

from .library import low_text, open_pdf, title_key


MODELS = (Path(sys._MEIPASS) if getattr(sys, "frozen", False) else
          Path(__file__).resolve().parents[1] / ".build") / "retrieval-models"
INDEX = "retrieval-v1.sqlite3"
DIMENSIONS = 384
STRUCTURE_VERSION = 3


def models_available():
    return all((MODELS / name).is_file() for name in
               ("encoder.onnx", "encoder.json", "reranker.onnx", "reranker.json"))


@lru_cache
def tokenizer(name):
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    from tokenizers import Tokenizer

    result = Tokenizer.from_file(str(MODELS / f"{name}.json"))
    result.no_padding()
    result.no_truncation()
    return result


@lru_cache
def model(name):
    import onnxruntime
    from tokenizers import Tokenizer

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = min(os.cpu_count() or 1, 6)
    session = onnxruntime.InferenceSession(str(MODELS / f"{name}.onnx"), options,
                                          providers=["CPUExecutionProvider"])
    processor = Tokenizer.from_file(str(MODELS / f"{name}.json"))
    processor.enable_padding()
    processor.enable_truncation(max_length=512)
    return session, processor


def infer(name, texts):
    import numpy as np

    session, processor = model(name)
    outputs = []
    for offset in range(0, len(texts), 16):
        batch = processor.encode_batch(texts[offset:offset + 16])
        inputs = {"input_ids": np.asarray([item.ids for item in batch], dtype=np.int64),
                  "attention_mask": np.asarray([item.attention_mask for item in batch], dtype=np.int64),
                  "token_type_ids": np.asarray([item.type_ids for item in batch], dtype=np.int64)}
        outputs.append(session.run(None, inputs)[0])
    return np.concatenate(outputs)


def windows(text, processor):
    text = " ".join(text.split())
    offsets = (processor.encode(text, add_special_tokens=False).offsets if processor else
               [match.span() for match in re.finditer(r"\S+", text)])
    for start in range(0, len(offsets), 256):
        end = min(start + 320, len(offsets))
        yield text[offsets[start][0]:offsets[end - 1][1]]
        if end == len(offsets):
            break


def catalog(library):
    available = models_available()
    with library.connect() as db:
        rows = db.execute("""SELECT id,title,authors,year,doi,venue,abstract,file_path,file_sha256,created_at
                             FROM documents WHERE status='active' ORDER BY id""").fetchall()
        sources = {}
        for key, number, method in db.execute("SELECT document_id,number,text_source FROM pages WHERE text_source!='file_order'"):
            sources.setdefault(key, {})[number] = method
    records = {}
    for row in rows:
        stamp = list(row)
        page_sources = sources.get(row["id"], {})
        if page_sources:
            stamp.append(sorted(page_sources.items()))
        if not available:
            stamp.append("whitespace")
        if row["file_path"]:
            try:
                stat = (library.root / row["file_path"]).stat()
                stamp.extend([stat.st_size, stat.st_mtime_ns])
            except FileNotFoundError:
                stamp.append("missing")
        records[row["id"]] = dict(row) | {"stamp": json.dumps(stamp, ensure_ascii=False), "sources": page_sources}
    return records


def source_pages(library, record):
    library._document_fingerprint(record)
    with library.connect() as db:
        return db.execute("SELECT number,text FROM pages WHERE document_id=? ORDER BY number",
                          (record["id"],)).fetchall()


def index_document(db, library, record, processor):
    citation = " ".join([record["title"], *json.loads(record["authors"]), record["doi"],
                         record["venue"], record["abstract"]])
    issue = ""
    try:
        pages = source_pages(library, record)
    except (OSError, ValueError, RuntimeError) as error:
        pages, issue = [], str(error)
    low = [number for number, text in pages if low_text(text)]
    opening = title_key(pages[0][1][:1200])[:500] if pages else ""
    first = db.execute("SELECT coalesce(max(rowid),0)+1 FROM passages").fetchone()[0]
    rows = ((part, number) for number, text in [(0, citation), *pages] for part in windows(text, processor))
    db.executemany("INSERT INTO passages(text,page) VALUES(?,?)", rows)
    last = db.execute("SELECT max(rowid) FROM passages").fetchone()[0]
    db.execute("INSERT INTO papers VALUES(?,?,?,?,?,?,?,?,NULL)",
               (record["id"], record["stamp"], first, last, len(pages), json.dumps(low), opening, issue))


def index_structure(db, library, record):
    """Store only offsets into the original pages. Reuse the existing passage vectors."""
    from .structure import blocks, headings, source_abstract
    key = record["id"]
    with library.connect() as catalog_db:
        rows = catalog_db.execute("SELECT number,text,text_source FROM pages WHERE document_id=? ORDER BY number",
                                  (key,)).fetchall()
    spans = {}
    path = record["file_path"]
    with open_pdf(library.root / path) if path else nullcontext() as pdf:
        sections = headings(key, rows, pdf.get_toc() if pdf else [])
        abstract = source_abstract(key, rows)
        for row in rows:
            page = row["number"]
            parts = blocks(key, row, pdf[page-1] if pdf else None, sections, abstract)
            spans[page] = [(p["start"], p["end"], p["kind"]) for p in parts]
    data = json.dumps([sections, spans], ensure_ascii=False, separators=(",", ":"))
    # Another reader may have parsed this paper or replaced its index during extraction.
    with db:
        db.execute("""INSERT OR IGNORE INTO structures
                    SELECT id,? FROM papers WHERE id=? AND stamp=?""", (data, key, record["stamp"]))


def snapshot(db, records):
    indexed = {row["id"]: row for row in db.execute("""
        SELECT id,stamp,first,last,pages,low,opening,issue,vectors IS NOT NULL AS ready,
               structures.id IS NOT NULL AS structured FROM papers LEFT JOIN structures USING(id)""")}
    valid = {key: row for key, row in indexed.items()
             if key in records and records[key]["stamp"] == row["stamp"]}
    return valid, indexed.keys() - valid.keys()


def open_index(library):
    db = sqlite3.connect(library.root / INDEX, timeout=60)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS papers(
            id TEXT PRIMARY KEY, stamp TEXT, first INTEGER, last INTEGER, pages INTEGER,
            low TEXT, opening TEXT, issue TEXT, vectors BLOB);
        CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(
            text, page UNINDEXED, tokenize='porter unicode61');
        CREATE TABLE IF NOT EXISTS structures(id TEXT PRIMARY KEY, data TEXT NOT NULL);
    """)
    if db.execute("PRAGMA user_version").fetchone()[0] < STRUCTURE_VERSION:
        # Source offsets depend on the parser. Passage text and vectors remain valid.
        with db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] < STRUCTURE_VERSION:
                db.execute("DELETE FROM structures")
                with library.connect() as catalog_db:
                    for key, in db.execute("SELECT id FROM papers WHERE pages>0").fetchall():
                        pages = catalog_db.execute("SELECT number,text FROM pages WHERE document_id=? ORDER BY number", (key,))
                        low = [number for number, text in pages if low_text(text)]
                        db.execute("UPDATE papers SET low=? WHERE id=?", (json.dumps(low), key))
                db.execute(f"PRAGMA user_version={STRUCTURE_VERSION}")
    return db


def synchronize(db, library, *, build=False, progress=None, encode=None):
    available = models_available()
    db.execute("BEGIN IMMEDIATE")
    records = catalog(library)
    valid, obsolete = snapshot(db, records)
    for key in obsolete:
        db.execute("""DELETE FROM passages WHERE rowid BETWEEN
                      (SELECT first FROM papers WHERE id=?) AND (SELECT last FROM papers WHERE id=?)""",
                   (key, key))
        db.execute("DELETE FROM papers WHERE id=?", (key,))
        db.execute("DELETE FROM structures WHERE id=?", (key,))
    pending = [record for key, record in records.items() if key not in valid]
    for number, record in enumerate(pending, 1):
        index_document(db, library, record, tokenizer("encoder") if available else None)
        if progress and number % 25 == 0:
            progress("pages", number, len(pending))
    db.commit()
    if build:
        missing = db.execute("""SELECT id FROM papers LEFT JOIN structures USING(id)
                                WHERE structures.id IS NULL AND issue='' ORDER BY id""").fetchall()
        for number, (key,) in enumerate(missing, 1):
            if key in records:
                index_structure(db, library, records[key])
            if progress and (number % 25 == 0 or number == len(missing)):
                progress("structure", number, len(missing))
    if not available:
        return
    jobs = db.execute("SELECT id,first,last,stamp FROM papers WHERE vectors IS NULL ORDER BY id").fetchall()
    if not build and sum(job["last"] - job["first"] + 1 for job in jobs) > 160:
        return
    for number, job in enumerate(jobs, 1):
        texts = [row[0] for row in db.execute(
            "SELECT text FROM passages WHERE rowid BETWEEN ? AND ? ORDER BY rowid", (job["first"], job["last"]))]
        if not texts:
            continue
        vectors = encode(texts) if encode else infer("encoder", texts)
        with db:
            db.execute("UPDATE papers SET vectors=? WHERE id=? AND stamp=? AND first=? AND last=?",
                       (vectors.astype("<f2").tobytes(), job["id"], job["stamp"], job["first"], job["last"]))
        if progress:
            progress("vectors", number, len(jobs))


def index_status(library, *, build=False, progress=None, encode=None):
    with closing(open_index(library)) as db:
        if build:
            synchronize(db, library, build=True, progress=progress, encode=encode)
        records = catalog(library)
        valid, obsolete = snapshot(db, records)
        return {"models": models_available(), "active": len(records), "indexed": len(valid),
                "structured": sum(row["structured"] for row in valid.values()),
                "embedded": sum(row["ready"] for row in valid.values()), "obsolete": len(obsolete),
                "pages": sum(row["pages"] for row in valid.values()),
                "passages": sum(row["last"] - row["first"] + 1 for row in valid.values()),
                "low_text_pages": sum(len(json.loads(row["low"])) for row in valid.values()),
                "errors": {key: row["issue"] for key, row in valid.items() if row["issue"]}}
