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
    result.add_argument("--desktop", action="store_true", help=argparse.SUPPRESS)
    commands = result.add_subparsers(dest="command")
    retrieve = commands.add_parser("retrieve", help="Find papers and original passages for an English research question")
    retrieve.add_argument("query")
    retrieve.add_argument("--problem", default="", help="Scientific task and domain")
    retrieve.add_argument("--mechanism", default="", help="Plausible technical approaches")
    retrieve.add_argument("--constraints", default="", help="Required conditions and tolerances")
    retrieve.add_argument("--keywords", default="", help="Short lexical query for technical terms")
    retrieve.add_argument("--paper", action="append", default=[], help="Search only this active document, repeat for more")
    retrieve.add_argument("--require", default="", help="With --paper, return excerpts containing this literal phrase")
    retrieve.add_argument("--limit", type=int, default=10, help="Number of papers, 1 to 10")
    retrieve.add_argument("--evidence", type=int, default=3, help="Excerpts per paper, 0 to 3")
    search = commands.add_parser("search", help="Browse records or match exact terms in a catalog field, source or analysis")
    search.add_argument("query", nargs="?", default="", help="Omit to browse the catalog")
    search.add_argument("--status", choices=["active", "trashed"], default="active")
    search.add_argument("--scope", choices=["all", "metadata", "fulltext", "analysis"], default="all")
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--phrase", action="store_true", help="Match consecutive normalized tokens in order")
    search.add_argument("--field", choices=SEARCH_COLUMNS, help="Require the query in one bibliographic field")
    search.add_argument("--offset", type=int, default=0)
    search.add_argument("--recent", type=int, metavar="DAYS", help="Maximum days since import")
    search.add_argument("--without-analysis", action="store_true", help="Select papers without stored findings")
    output = search.add_mutually_exclusive_group()
    output.add_argument("--fields", help="Return id and selected fields " + ",".join(RECORD_FIELDS + MATCH_FIELDS + ("evidence_id",)))
    output.add_argument("--ids-only", action="store_true", help="Return identifiers as strings")
    show = commands.add_parser("show", help="Inspect records in the requested order")
    show.add_argument("ids", nargs="+")
    show.add_argument("--fields", help="Return id and selected fields: " + ",".join(RECORD_FIELDS))
    show.add_argument("--analyses", action="store_true", help="Include all stored analyses")
    read = commands.add_parser("read", help="Read up to 20 consecutive physical pages")
    read.add_argument("id")
    read.add_argument("--first", type=int, default=1)
    read.add_argument("--last", type=int)
    add = commands.add_parser("import", help="Import PDF files or directories")
    add.add_argument("paths", nargs="+", type=Path)
    add.add_argument("--metadata", type=Path, help="Bibliographic JSON for one PDF")
    add.add_argument("--recursive", action="store_true", help="Include PDFs in subdirectories")
    update = commands.add_parser("update", help="Edit bibliographic fields or the import snapshot")
    update.add_argument("id")
    update.add_argument("--changes", type=Path, required=True, help="JSON file containing changed fields")
    update.add_argument("--revision", type=int, required=True)
    batch = commands.add_parser("batch", help="Prepare, review and import scientific explanations")
    batches = batch.add_subparsers(dest="operation", required=True)
    plan = batches.add_parser("plan", help="Select recent or requested papers")
    selection = plan.add_mutually_exclusive_group()
    selection.add_argument("--limit", type=int, default=20, help="Number of recent papers to select (default 20)")
    selection.add_argument("--paper", action="append", help="Select a paper by identifier, repeat for more")
    plan.add_argument("--output", type=Path, help="Write tasks to a new or empty folder")
    review = batches.add_parser("review", help="Prepare independent questions for a reader of the analysis")
    review.add_argument("folder", type=Path)
    review.add_argument("id")
    review.add_argument("--report", action="store_true", help="Summarize reviewer judgments and missing reasoning")
    batch = batches.add_parser("import", help="Preview results and list outstanding tasks")
    batch.add_argument("folder", type=Path)
    batch.add_argument("--apply", action="store_true", help="Save each valid result to the library")
    findings = commands.add_parser("findings", help="Read the central idea and ordered explanation of a paper")
    findings.add_argument("id")
    selection = findings.add_mutually_exclusive_group()
    selection.add_argument("question", nargs="?", help="Rank findings for an English question")
    selection.add_argument("--finding", help="Show a named finding, its basis and dependent findings")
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
    admin.add_parser("doctor", help="Inspect files, evidence references and search indexes")
    admin.add_parser("check-update", help="Check for a newer PaperMaster release")
    index = admin.add_parser("index", help="Update the passage and semantic indexes")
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
        if command in {"library", "batch", "share"}:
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
        read_only = command in {"retrieve", "read", "findings", "batch plan", "batch review"} or (
            command == "batch import" and not args.apply) or (command == "library index" and not args.rebuild)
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
        elif command == "retrieve":
            value = library.retrieve(args.query, problem=args.problem, mechanism=args.mechanism,
                                     constraints=args.constraints, keywords=args.keywords, papers=args.paper,
                                     limit=args.limit, evidence=args.evidence, require=args.require)
        elif command == "search":
            value = library.search(args.query, args.scope, args.limit, args.offset, fields=args.fields,
                                   ids_only=args.ids_only, recent=args.recent, without_analysis=args.without_analysis,
                                   phrase=args.phrase, field=args.field, status=args.status)
        elif command == "show":
            if len(args.ids) == 1:
                value = library.get(args.ids[0], args.analyses, args.fields)
            else:
                value = library.get_many(args.ids, args.analyses, args.fields)
        elif command == "read":
            value = library.read(args.id, args.first, args.last)
        elif command == "import":
            metadata = json.loads(args.metadata.read_text(encoding="utf-8-sig")) if args.metadata else None
            value = library.import_paths(args.paths, metadata, args.recursive)
        elif command == "update":
            value = library.update(args.id, json.loads(args.changes.read_text(encoding="utf-8-sig")), args.revision)
        elif command == "batch plan":
            value = library.analysis_plan(args.limit, args.output, args.paper)
        elif command == "batch review":
            from .batches import review_paper
            value = review_paper(library, args.folder, args.id, args.report)
        elif command == "batch import":
            value = library.import_analyses(args.folder, args.apply)
        elif command == "findings":
            from .findings import findings
            value = findings(library, args.id, args.question, args.finding)
        elif command == "trash":
            value = library.trash_many(args.ids, args.reason, args.retain)
        elif command == "restore":
            value = library.restore_many(args.ids)
        elif command == "library history":
            value = library.history(args.id)
        elif command == "export":
            value = library.export_bibtex(args.ids)
            if args.output:
                args.output.write_text(value, encoding="utf-8")
                value = {"output": str(args.output.resolve())}
            else:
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
        if command == "show" and len(args.ids) > 1 and value["errors"]:
            raise SystemExit(3 if value["results"] else 1)
        if command in {"import", "share import", "batch import"} and value.get("errors"):
            successful = any(value.get(key) for key in ("imported", "reused", "merged", "skipped", "ready", "current"))
            raise SystemExit(3 if successful else 1)
    except (ValueError, OSError, sqlite3.Error) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
