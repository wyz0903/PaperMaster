"""Desktop, command-line, and agent entry points."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from . import __version__
from .library import Library, MATCH_FIELDS, RECORD_FIELDS, SEARCH_COLUMNS
from .updates import check_update


def parser():
    result = argparse.ArgumentParser(description="PaperMaster literature database for research agents")
    result.add_argument("--version", action="version", version=f"PaperMaster {__version__}")
    result.add_argument("--library", type=Path, help="Independent library directory")
    result.add_argument("--process-download", help=argparse.SUPPRESS)
    result.add_argument("--desktop", action="store_true", help=argparse.SUPPRESS)
    commands = result.add_subparsers(dest="command")
    find = commands.add_parser("find", help="Search OpenAlex for publications and open copies")
    source = find.add_mutually_exclusive_group(required=True)
    source.add_argument("query", nargs="?", help="Public search terms or a digital object identifier")
    source.add_argument("--access", action="store_true", help="Read local school access settings")
    find.add_argument("--limit", type=int, default=5, help="Works per topic search, 1 to 25")
    verify = commands.add_parser("verify", help="Compare local records with Crossref and DataCite")
    verify.add_argument("documents", nargs="+", help="Local document identifiers")
    verify.add_argument("--apply-missing", action="store_true", help="Fill verified empty fields on unedited articles")
    download = commands.add_parser("download", help="Review, download and import a selected list")
    actions = download.add_subparsers(dest="action", required=True)
    actions.add_parser("submit", help="Prepare a draft without downloading files").add_argument(
        "file", help="JSON array of selected records or identifiers, or - for standard input")
    for action, help_text in (
        ("confirm", "Start a draft only after approval in chat"),
        ("status", "Inspect progress, connection and recovery steps"),
        ("cancel", "Cancel a draft or stop remaining downloads"),
        ("resume", "Resume after restoring browser access or resolving a timeout"),
    ):
        actions.add_parser(action, help=help_text).add_argument("batch")
    review = commands.add_parser("review", help="Track a full reading of one or more papers")
    steps = review.add_subparsers(dest="operation", required=True)
    for name, help_text in (("plan", "Measure text size and check original files"),
                            ("start", "Begin a new full-text review and return the first batch")):
        step = steps.add_parser(name, help=help_text)
        step.add_argument("ids", nargs="+", help="All selected document identifiers")
        if name == "start":
            step.add_argument("--question", required=True, help="Original question or claim, including its scope")
    for name, help_text in (("next", "Read the pending batch or record its evidence and advance"),
                            ("view", "Render a current page for visual inspection"),
                            ("notes", "Recall ten recorded batches with page evidence"),
                            ("finish", "Check coverage and document versions before synthesis"),
                            ("discard", "Delete this local review and its notes")):
        step = steps.add_parser(name, help=help_text)
        step.add_argument("session")
        if name == "next":
            step.add_argument("--ack", type=int, help="Current batch number")
            step.add_argument("--quote", action="append", default=[], help="Repeat for each quote page in order")
            step.add_argument("--note", help="Evidence, limitations and implications for the original question")
        elif name == "view":
            step.add_argument("page", type=int)
            step.add_argument("--output", type=Path)
        elif name == "notes":
            step.add_argument("--first", type=int, default=1, help="First batch number")
    retrieve = commands.add_parser("retrieve", help="Screen candidates or locate evidence")
    retrieve.add_argument("query")
    retrieve.add_argument("--problem", default="", help="Scientific task and domain")
    retrieve.add_argument("--mechanism", default="", help="Plausible technical approaches")
    retrieve.add_argument("--constraints", default="", help="Required conditions and tolerances")
    retrieve.add_argument("--keywords", default="", help="Short lexical query for technical terms")
    retrieve.add_argument("--paper", action="append", default=[], help="Search only this active document, repeat for more")
    retrieve.add_argument("--require", default="", help="With --paper, return excerpts containing this literal phrase")
    retrieve.add_argument("--limit", type=int, default=10, help="Number of papers, 1 to 10")
    retrieve.add_argument("--evidence", type=int, default=3, help="Maximum excerpts per paper, 0 to 3. Use --paper for details beyond the first two papers")
    search = commands.add_parser("search", help="Browse records or match exact terms in bibliographic fields or original text")
    search.add_argument("query", nargs="?", default="", help="Omit to browse the catalog")
    search.add_argument("--status", choices=["active", "trashed"], default="active")
    search.add_argument("--scope", choices=["all", "metadata", "fulltext"], default="all")
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--phrase", action="store_true", help="Match consecutive normalized tokens in order")
    search.add_argument("--field", choices=SEARCH_COLUMNS, help="Require the query in one bibliographic field")
    search.add_argument("--offset", type=int, default=0)
    search.add_argument("--recent", type=int, metavar="DAYS", help="Maximum days since import")
    search.add_argument("--year-from", type=int, help="Earliest publication year, inclusive")
    search.add_argument("--year-to", type=int, help="Latest publication year, inclusive")
    search.add_argument("--author", default="", help="Part of one author's name")
    search.add_argument("--venue", default="", help="Part of a journal or conference name")
    output = search.add_mutually_exclusive_group()
    output.add_argument("--fields", help="Return id and selected fields " + ",".join(RECORD_FIELDS + MATCH_FIELDS + ("evidence_id",)))
    output.add_argument("--ids-only", action="store_true", help="Return identifiers as strings")
    show = commands.add_parser("show", help="Inspect records in the requested order")
    show.add_argument("ids", nargs="+")
    show.add_argument("--fields", help="Return id and selected fields: " + ",".join(RECORD_FIELDS))
    outline = commands.add_parser("outline", help="List sections, locate the abstract or inspect a page")
    outline.add_argument("id")
    target = outline.add_mutually_exclusive_group()
    target.add_argument("--sections-only", action="store_true", help="List section titles, levels, page ranges and identifiers")
    target.add_argument("--page", type=int, help="Inspect one physical page")
    read = commands.add_parser("read", help="Read a block, section or up to 20 consecutive physical pages")
    read.add_argument("id")
    read.add_argument("--first", type=int)
    read.add_argument("--last", type=int)
    target = read.add_mutually_exclusive_group()
    target.add_argument("--section", help="Read a section and its subsections by identifier from outline. Continue with --first NEXT_PAGE")
    target.add_argument("--block", help="Block identifier from outline --page")
    view = commands.add_parser("view", help="Render an original page, figure, formula or table to a PNG file")
    view.add_argument("id")
    target = view.add_mutually_exclusive_group(required=True)
    target.add_argument("--page", type=int, help="Physical page number")
    target.add_argument("--region", help="Region identifier from outline --page")
    view.add_argument("--clip", type=float, nargs=4, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                      help="With --page, crop in unrotated page points")
    view.add_argument("--output", type=Path, help="New .png file, default a unique temporary file")
    add = commands.add_parser("import", help="Import PDF files or directories")
    add.add_argument("paths", nargs="+", type=Path)
    add.add_argument("--metadata", type=Path, help="Bibliographic JSON for one PDF")
    add.add_argument("--recursive", action="store_true", help="Include PDFs in subdirectories")
    update = commands.add_parser("update", help="Edit bibliographic fields or the import snapshot")
    update.add_argument("id")
    update.add_argument("--changes", type=Path, required=True, help="JSON file containing changed fields")
    update.add_argument("--revision", type=int, required=True)
    trash = commands.add_parser("trash", help="Move records to trash")
    trash.add_argument("ids", nargs="+")
    trash.add_argument("--reason", required=True)
    trash.add_argument("--retain")
    restore = commands.add_parser("restore", help="Restore trashed records")
    restore.add_argument("ids", nargs="+")
    replace = commands.add_parser("replace", help="Retain an imported replacement and move the old version to trash")
    replace.add_argument("id")
    replace.add_argument("replacement_id")
    replace.add_argument("--revision", type=int, required=True)
    export = commands.add_parser("export", help="Export BibTeX citations")
    export.add_argument("ids", nargs="+")
    export.add_argument("--output", type=Path)
    share = commands.add_parser("share", help="Exchange selected papers between libraries")
    bundles = share.add_subparsers(dest="operation", required=True)
    bundle = bundles.add_parser("export", help="Create a portable share bundle")
    bundle.add_argument("ids", nargs="+")
    bundle.add_argument("--output", type=Path, required=True)
    receive = bundles.add_parser("import", help="Inspect a portable share bundle before importing")
    receive.add_argument("path", type=Path)
    group = receive.add_mutually_exclusive_group()
    group.add_argument("--apply", action="store_true", help="Import papers without conflicts")
    group.add_argument("--resolutions", type=Path, help="JSON mapping from bundle key to id, revision, and resolution")
    tools = commands.add_parser("library", help="Inspect the database, manage indexes, backups and trash")
    admin = tools.add_subparsers(dest="operation", required=True)
    admin.add_parser("status", help="Show library location and counts")
    admin.add_parser("doctor", help="Inspect files, page sequences and search indexes")
    admin.add_parser("check-update", help="Check for a newer PaperMaster release")
    index = admin.add_parser("index", help="Update structure, passage and semantic indexes")
    mode = index.add_mutually_exclusive_group()
    mode.add_argument("--status", action="store_true", help="Show coverage and source errors")
    mode.add_argument("--rebuild", action="store_true", help="Also rebuild catalog and full-text indexes")
    admin.add_parser("duplicates", help="Find duplicate candidates")
    history = admin.add_parser("history", help="Read the change history for a record")
    history.add_argument("id")
    backup = admin.add_parser("backup", help="Copy the library to an empty directory")
    backup.add_argument("--output", type=Path, required=True)
    restore = admin.add_parser("restore", help="Copy a backup to an empty library directory")
    restore.add_argument("source", type=Path)
    restore.add_argument("--destination", type=Path, required=True)
    purge = admin.add_parser("purge", help="Permanently delete selected trashed papers")
    purge.add_argument("ids", nargs="*")
    purge.add_argument("--all", action="store_true")
    purge.add_argument("--confirm-permanent", action="store_true", required=True)
    return result


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    argument_parser = parser()
    args = argument_parser.parse_args()
    if args.process_download:
        from browser.collection import process_public
        process_public(args.process_download)
        return
    if args.command is None and not args.desktop:
        argument_parser.print_help()
        return
    try:
        command = args.command
        if args.desktop:
            if command:
                argument_parser.error("Choose a command or the desktop connection.")
            from .bridge import serve
            library = Library(args.library)
            with library.session():
                serve(library)
            return
        if command == "verify":
            from .verify_papers import verify_records
            raise SystemExit(verify_records(Library(args.library), args))
        if command == "find":
            from .find_papers import find
            print(json.dumps(find(args), ensure_ascii=False))
            return
        if command == "download":
            from .download_papers import download
            print(json.dumps(download(args), ensure_ascii=False))
            return
        if command in {"library", "share"}:
            command = command + " " + args.operation
        if command == "library check-update":
            value = check_update()
            print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
            return
        if command in {"library doctor", "library backup", "library restore"}:
            from .maintenance import copy_library, doctor
            if command == "library doctor":
                value = doctor(args.library)
            elif command == "library backup":
                value = copy_library(args.library, args.output)
            else:
                value = copy_library(args.source, args.destination)
            print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
            if value.get("ok") is False:
                raise SystemExit(1)
            return
        read_only = command in {"review", "retrieve", "read", "outline", "view"} or (command == "library index" and not args.rebuild)
        library = Library(args.library, read_only=read_only)
        if command == "library status":
            value = library.stats()
        elif command == "library duplicates":
            value = library.duplicates()
        elif command == "library purge":
            if bool(args.ids) == args.all:
                raise ValueError("Provide trashed paper identifiers or --all.")
            value = library.empty_trash(args.confirm_permanent) if args.all else library.delete_documents(
                args.ids, args.confirm_permanent)
        elif command == "replace":
            value = library.replace_document(args.id, args.replacement_id, args.revision)
        elif command == "library index":
            from .retrieval_index import index_status

            def progress(stage, number, total):
                if number % 25 == 0 or number == total:
                    print(f"{stage} {number}/{total}", file=sys.stderr, flush=True)

            if args.rebuild:
                library.reindex()
            value = index_status(library, build=not args.status, progress=progress)
        elif command == "review":
            from .review import review
            value = review(library, args)
        elif command == "retrieve":
            value = library.retrieve(args.query, problem=args.problem, mechanism=args.mechanism,
                                     constraints=args.constraints, keywords=args.keywords, papers=args.paper,
                                     limit=args.limit, evidence=args.evidence, require=args.require)
        elif command == "search":
            value = library.search(args.query, args.scope, args.limit, args.offset, fields=args.fields,
                                   ids_only=args.ids_only, recent=args.recent,
                                   year_from=args.year_from, year_to=args.year_to,
                                   author=args.author, venue=args.venue,
                                   phrase=args.phrase, field=args.field, status=args.status)
        elif command == "show":
            if len(args.ids) == 1:
                value = library.get(args.ids[0], args.fields)
            else:
                value = library.get_many(args.ids, args.fields)
        elif command == "outline":
            value = library.outline(args.id, args.page, sections_only=args.sections_only)
        elif command == "read":
            value = library.read(args.id, args.first, args.last, section=args.section, block=args.block)
        elif command == "view":
            value = library.view(args.id, page=args.page, region=args.region, clip=args.clip, output=args.output)
        elif command == "import":
            metadata = json.loads(args.metadata.read_text(encoding="utf-8-sig")) if args.metadata else None
            value = library.import_paths(args.paths, metadata, args.recursive)
        elif command == "update":
            value = library.update(args.id, json.loads(args.changes.read_text(encoding="utf-8-sig")), args.revision)
        elif command == "trash":
            value = library.trash_many(args.ids, args.reason, args.retain)
        elif command == "restore":
            value = library.restore_many(args.ids)
        elif command == "library history":
            value = library.history(args.id)
        elif command == "export":
            value = library.export_bibtex(args.ids, args.output)
            if not args.output:
                print(value)
                return
        elif command == "share export":
            value = library.export_bundle(args.ids, args.output)
        elif command == "share import":
            if not args.apply and not args.resolutions:
                value = library.inspect_bundle(args.path)
            else:
                resolutions = json.loads(args.resolutions.read_text(encoding="utf-8-sig")) if args.resolutions else None
                value = library.import_bundle(args.path, resolutions)
        print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
        if command in {"show", "trash", "restore"} and len(args.ids) > 1 and value["errors"]:
            raise SystemExit(3 if value["results"] else 1)
        if command in {"import", "share import"} and value.get("errors"):
            successful = any(value.get(key) for key in ("imported", "reused", "merged", "skipped"))
            raise SystemExit(3 if successful else 1)
    except (ValueError, OSError, sqlite3.Error) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
