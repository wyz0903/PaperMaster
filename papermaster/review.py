"""Sequential full-text reading with locally recorded page evidence."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import uuid

from .library import low_text, open_pdf


TEXT_BYTES = 12000


def document(library, key):
    with library.connect() as db:
        db.execute("BEGIN")
        row = db.execute("""SELECT id,file_path,file_sha256,revision FROM documents
                            WHERE id=? AND status='active'""", (key,)).fetchone()
        pages = db.execute("""SELECT number,text,text_source FROM pages
                              WHERE document_id=? ORDER BY number""", (key,)).fetchall()
    if not row or not row["file_path"] or not pages:
        raise ValueError(f"Import the complete source for active document {key} before review.")
    library._document_fingerprint(row)
    with open_pdf(library.root / row["file_path"]) as pdf:
        if pdf.page_count != len(pages) or any(p["number"] != i for i, p in enumerate(pages, 1)):
            raise ValueError(f"Restore all physical pages of document {key} before review.")
    digest = hashlib.sha256()
    size = 0
    for page in pages:
        digest.update(json.dumps(tuple(page), ensure_ascii=False).encode())
        size += len(page["text"].encode())
    version = {"id": key, "revision": row["revision"], "file_sha256": row["file_sha256"],
               "pages": len(pages), "bytes": size, "pages_sha256": digest.hexdigest()}
    return version, pages


def checked(library, saved):
    version, pages = document(library, saved["id"])
    if version != saved:
        raise ValueError(f"Document {saved['id']} changed. Start a new review.")
    return pages


def batch(rows, offset):
    """Preserve every character and split only pages larger than the text budget."""
    parts = []
    remaining = TEXT_BYTES
    for row in rows:
        text = row["text"]
        content = text[offset:]
        encoded = json.dumps(content, ensure_ascii=False).encode()
        if len(encoded) > remaining:
            if parts:
                break
            # Use character boundaries even in multilingual documents and escaped strings.
            left, right = 1, min(len(content), remaining)
            while left < right:
                middle = (left + right + 1) // 2
                if len(json.dumps(content[:middle], ensure_ascii=False).encode()) <= remaining:
                    left = middle
                else:
                    right = middle - 1
            content = content[:min(left, len(content) - 80)]
        end = offset + len(content)
        visual = low_text(content) or row["text_source"] in ("optical_character_recognition", "ocr")
        parts.append({"page": row["number"], "start": offset, "end": end, "continued": end < len(text),
                      "text_source": row["text_source"], "visual_required": visual, "text": content})
        if end < len(text) or len(parts) == 5:
            break
        remaining -= len(encoded)
        offset = 0
    return parts


def current(library, state):
    doc = state["documents"][state["index"]]
    pages = checked(library, doc)
    start = state["page"] - 1
    return batch(pages[start:start+5], state["offset"])


def acknowledge(state, parts, args):
    if args.ack != len(state["notes"]) + 1:
        raise ValueError("Use the current batch number. Run review next SESSION to read it again.")
    if not args.note or not args.note.strip():
        raise ValueError("Record the evidence, scope or unresolved issues in --note.")
    quotes = iter(args.quote)
    evidence = []
    for part in parts:
        page = part["page"]
        if part["visual_required"] and page not in state["rendered"]:
            raise ValueError(f"Run review view SESSION {page} and inspect the returned image first.")
        item = {k: part[k] for k in ("page", "start", "end")}
        if page in state["rendered"]:
            item["rendered"] = True
        if not part["visual_required"]:
            quote = " ".join(next(quotes, "").split())
            source = " ".join(part["text"].split())
            if len(quote.replace(" ", "")) < 12 or quote not in source:
                raise ValueError(f"Supply an exact --quote from page {page} in page order (at least 12 non-whitespace characters).")
            item["quote"] = quote
        evidence.append(item)
    if next(quotes, None) is not None:
        raise ValueError("Supply one --quote per listed quote page, in order.")
    doc = state["documents"][state["index"]]
    state["notes"].append({"id": doc["id"], "batch": args.ack, "note": args.note.strip(), "evidence": evidence})
    last = parts[-1]
    state["page"] = last["page"] if last["continued"] else last["page"] + 1
    state["offset"] = last["end"] if last["continued"] else 0
    state["rendered"] = []
    if state["page"] > doc["pages"]:
        state["index"] += 1
        state["page"] = 1


def advance(library, state, args):
    docs = state["documents"]
    if args.operation == "notes":
        if args.first < 1:
            raise ValueError("Choose a positive first batch number.")
        notes = state["notes"]
        return {"question": state["question"], "notes": notes[args.first-1:args.first+9],
                "next_batch": args.first+10 if len(notes) >= args.first+10 else None}
    if args.operation == "finish":
        if state["index"] < len(docs):
            raise ValueError(f"Review incomplete. Continue with review next {args.session}.")
        for doc in docs:
            checked(library, doc)
        return {"coverage": "complete", "question": state["question"], "batches": len(state["notes"]),
                "action": "Check decisive pages and counterevidence. Report any unresolved gaps.",
                "documents": [{k: d[k] for k in ("id", "revision", "pages")} for d in docs]}
    if state["index"] == len(docs):
        raise ValueError("All batches are recorded. Run review finish SESSION.")
    parts = current(library, state)
    if args.operation == "view":
        if args.page not in [p["page"] for p in parts]:
            raise ValueError("Choose a page in the current batch.")
        image = library.view(docs[state["index"]]["id"], page=args.page, output=args.output)
        if args.page not in state["rendered"]:
            state["rendered"].append(args.page)
        return image
    if args.operation == "next" and (args.ack is not None or args.note or args.quote):
        acknowledge(state, parts, args)
        if state["index"] == len(docs):
            return {"coverage": "pending_check", "action": f"Run papermaster review finish {args.session}."}
        parts = current(library, state)
    doc = docs[state["index"]]
    return {"coverage": "incomplete", "question": state["question"], "id": doc["id"],
            "pages": doc["pages"], "batch": len(state["notes"])+1,
            "quote_pages": [p["page"] for p in parts if not p["visual_required"]],
            "view_pages": [p["page"] for p in parts if p["visual_required"] and p["page"] not in state["rendered"]],
            "parts": parts}


def review(library, args):
    if args.operation in ("plan", "start"):
        docs = [document(library, key)[0] for key in dict.fromkeys(args.ids)]
        if args.operation == "plan":
            size = sum(d["bytes"] for d in docs)
            return {"documents": [{"id": d["id"], "pages": d["pages"], "text_bytes": d["bytes"]}
                                  for d in docs], "total_text_bytes": size,
                    "estimated_text_tokens": round(size / 3.73),
                    "estimate_basis": "Local study average of 3.73 bytes per token. Excludes images, notes and commands."}
        if not args.question.strip():
            raise ValueError("Supply the original question or claim.")
        session = uuid.uuid4().hex
        state = {"documents": docs, "question": args.question, "index": 0, "page": 1,
                 "offset": 0, "notes": [], "rendered": []}
    else:
        session = args.session
    folder = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "PaperMaster"
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "reviews.sqlite3")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS reviews (id TEXT PRIMARY KEY, library TEXT, data TEXT)")
        db.execute("BEGIN IMMEDIATE")
        if args.operation != "start":
            row = db.execute("SELECT data FROM reviews WHERE id=? AND library=?",
                             (session, str(library.root))).fetchone()
            if not row:
                raise ValueError("Unknown review for this library. Check the session identifier.")
            if args.operation == "discard":
                db.execute("DELETE FROM reviews WHERE id=?", (session,))
                return {"session": session, "discarded": True}
            state = json.loads(row[0])
        result = advance(library, state, args)
        if args.operation in ("start", "next", "view"):
            db.execute("INSERT OR REPLACE INTO reviews VALUES (?,?,?)",
                       (session, str(library.root), json.dumps(state, ensure_ascii=False)))
    return {"session": session, **result}
