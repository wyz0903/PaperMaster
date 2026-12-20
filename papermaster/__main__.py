"""Desktop, command-line, and agent entry points."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from . import __version__
from .library import Library, MATCH_FIELDS, RECORD_FIELDS, SEARCH_COLUMNS
from .updates import DEFAULT_REPOSITORY, check_update


def parser():
    result = argparse.ArgumentParser(description="PaperMaster literature database for research agents")
    result.add_argument("--version", action="version", version=f"PaperMaster {__version__}")
    result.add_argument("--library", type=Path, help="Independent library directory")
    commands = result.add_subparsers(dest="command")
    commands.add_parser("bridge", help="Serve the Electron application's local database connection")
    commands.add_parser("stats", help="Return live library counts")
    doctor_parser = commands.add_parser("doctor", help="Inspect files, evidence references, and search indexes")
    doctor_parser.add_argument("--check-update", action="store_true", help="Also query GitHub Releases for a newer version")
    update_check = commands.add_parser("check-update", help="Query GitHub Releases for a newer PaperMaster version")
    update_check.add_argument("--timeout", type=float, default=8.0, help="Network timeout in seconds")
    update_check.add_argument("--repo", default=DEFAULT_REPOSITORY, help="GitHub repository in owner/name format")
    backup = commands.add_parser("backup", help="Copy the database and managed PDFs to an empty directory")
    backup.add_argument("--output", type=Path, required=True)
    restore_backup = commands.add_parser("restore-backup", help="Restore a snapshot to a separate empty directory")
    restore_backup.add_argument("source", type=Path)
    restore_backup.add_argument("--destination", type=Path, required=True)
    commands.add_parser("verify-sources", help="Fill missing PDF fingerprints after matching stored pages")
    commands.add_parser("reindex", help="Rebuild all full-text search indexes")
    commands.add_parser("duplicates", help="Find duplicate candidates")
    empty = commands.add_parser("empty-trash", help="Permanently delete all trashed documents and managed evidence")
    empty.add_argument("--confirm-permanent", action="store_true")
    delete = commands.add_parser("delete", help="Permanently delete specified trashed documents")
    delete.add_argument("ids", nargs="+")
    delete.add_argument("--confirm-permanent", action="store_true")
    replace = commands.add_parser("replace", help="Retain an imported replacement and move the old version to trash")
    replace.add_argument("id")
    replace.add_argument("replacement_id")
    replace.add_argument("--revision", type=int, required=True)
    listing = commands.add_parser("list", help="List records and revisions")
    listing.add_argument("--status", choices=["active", "trashed"], default="active")
    listing.add_argument("--limit", type=int, default=100)
    discover = commands.add_parser("discover", help="Explore analogies through constraints and intermediate papers")
    discover.add_argument("query", nargs="?", default="")
    discover.add_argument("--seed", help="Active document identifier to start from")
    discover.add_argument("--limit", type=int, default=20)
    search = commands.add_parser("search", help="Rank matching papers and return excerpts")
    search.add_argument("query")
    search.add_argument("--scope", choices=["all", "metadata", "fulltext", "analysis"], default="all")
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--literal", action="store_true", help="Disable imported terminology expansion")
    search.add_argument("--phrase", action="store_true", help="Match consecutive normalized tokens in order")
    search.add_argument("--field", choices=SEARCH_COLUMNS, help="Require the query in one bibliographic field")
    search.add_argument("--rank", choices=["default", "evidence"], default="default", help="Prefer original pages with evidence")
    for command in (listing, search):
        command.add_argument("--offset", type=int, default=0)
        command.add_argument("--recent", type=int, metavar="DAYS", help="Maximum days since import")
        command.add_argument("--without-analysis", action="store_true", help="Only papers with no stored analysis")
        output = command.add_mutually_exclusive_group()
        names = RECORD_FIELDS + (MATCH_FIELDS + ("evidence_id",) if command is search else ())
        output.add_argument("--fields", help="Return id and selected fields: " + ",".join(names))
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
    analysis = commands.add_parser("analysis", help="Save an authored analysis with page evidence")
    analysis.add_argument("id")
    analysis.add_argument("--file", type=Path, required=True, help="JSON with author, summary, and optional sections and details")
    analysis.add_argument("--revision", type=int, required=True)
    trash = commands.add_parser("trash", help="Move records to trash")
    trash.add_argument("ids", nargs="+")
    trash.add_argument("--reason", required=True)
    trash.add_argument("--retain")
    restore = commands.add_parser("restore", help="Restore trashed records")
    restore.add_argument("ids", nargs="+")
    history = commands.add_parser("history", help="Read the change history for a record")
    history.add_argument("id")
    export = commands.add_parser("export", help="Export BibTeX citations")
    export.add_argument("ids", nargs="+")
    export.add_argument("--output", type=Path)
    bundle = commands.add_parser("export-bundle", help="Export selected documents as a portable share bundle")
    bundle.add_argument("ids", nargs="+")
    bundle.add_argument("--output", type=Path, required=True)
    receive = commands.add_parser("import-bundle", help="Inspect or import a portable share bundle")
    receive.add_argument("path", type=Path)
    group = receive.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="Report conflicts without changing the library")
    group.add_argument("--resolutions", type=Path, help="JSON mapping from bundle key to id, revision, and resolution")
    return result


def main():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    argument_parser = parser()
    args = argument_parser.parse_args()
    if args.command is None:
        argument_parser.print_help()
        return
    try:
        command = args.command
        if command == "check-update":
            value = check_update(repo=args.repo, timeout=args.timeout)
            print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
            return
        if command in {"doctor", "backup", "restore-backup"}:
            from .maintenance import copy_library, doctor
            if command == "doctor":
                value = doctor(args.library)
                if args.check_update:
                    try:
                        value["update"] = check_update()
                    except ValueError as error:
                        value["update"] = {"error": str(error)}
            elif command == "backup":
                value = copy_library(args.library, args.output)
            else:
                value = copy_library(args.source, args.destination)
            print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
            if value.get("ok") is False:
                raise SystemExit(1)
            return
        library = Library(args.library)
        if command == "bridge":
            from .bridge import serve
            with library.session():
                serve(library)
            return
        if command == "stats":
            value = library.stats()
        elif command == "verify-sources":
            value = library.verify_sources()
        elif command == "reindex":
            value = library.reindex()
        elif command == "duplicates":
            value = library.duplicates()
        elif command == "empty-trash":
            value = library.empty_trash(args.confirm_permanent)
        elif command == "delete":
            value = library.delete_documents(args.ids, args.confirm_permanent)
        elif command == "replace":
            value = library.replace_document(args.id, args.replacement_id, args.revision)
        elif command == "list":
            value = library.list(args.status, args.limit, args.offset, fields=args.fields, ids_only=args.ids_only,
                                 recent=args.recent, without_analysis=args.without_analysis)
        elif command == "discover":
            value = library.discover(args.query, seed=args.seed, limit=args.limit)
        elif command == "search":
            value = library.search(args.query, args.scope, args.limit, args.offset, args.literal, fields=args.fields,
                                   ids_only=args.ids_only, recent=args.recent, without_analysis=args.without_analysis,
                                   phrase=args.phrase, field=args.field, rank=args.rank)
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
        elif command == "analysis":
            value = library.save_analysis(args.id, json.loads(args.file.read_text(encoding="utf-8-sig")), args.revision)
        elif command == "trash":
            value = library.trash_many(args.ids, args.reason, args.retain)
        elif command == "restore":
            value = library.restore_many(args.ids)
        elif command == "history":
            value = library.history(args.id)
        elif command == "export":
            value = library.export_bibtex(args.ids)
            if args.output:
                args.output.write_text(value, encoding="utf-8")
                value = {"output": str(args.output.resolve())}
            else:
                print(value)
                return
        elif command == "export-bundle":
            value = library.export_bundle(args.ids, args.output)
        elif command == "import-bundle":
            if args.dry_run:
                value = library.inspect_bundle(args.path)
            else:
                resolutions = json.loads(args.resolutions.read_text(encoding="utf-8-sig")) if args.resolutions else None
                value = library.import_bundle(args.path, resolutions)
        print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
        if command == "show" and len(args.ids) > 1 and value["errors"]:
            raise SystemExit(3 if value["results"] else 1)
        if command in {"import", "import-bundle", "verify-sources"} and value.get("errors"):
            successful = any(value.get(key) for key in ("imported", "reused", "merged", "skipped", "verified"))
            raise SystemExit(3 if successful else 1)
    except (ValueError, OSError, sqlite3.Error) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
