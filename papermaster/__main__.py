"""Desktop, command-line, and agent entry points."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .library import Library


def parser():
    result = argparse.ArgumentParser(description="PaperMaster literature database for research agents")
    result.add_argument("--library", type=Path, help="Independent library directory")
    commands = result.add_subparsers(dest="command")
    commands.add_parser("bridge", help="Serve the Electron application's local database connection")
    commands.add_parser("stats", help="Return live library counts")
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
    listing = commands.add_parser("list")
    listing.add_argument("--status", choices=["active", "trashed"], default="active")
    listing.add_argument("--limit", type=int, default=100)
    listing.add_argument("--offset", type=int, default=0)
    search = commands.add_parser("search")
    search.add_argument("query")
    search.add_argument("--scope", choices=["all", "metadata", "fulltext", "analysis"], default="all")
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--offset", type=int, default=0)
    search.add_argument("--literal", action="store_true", help="Disable imported terminology expansion")
    show = commands.add_parser("show")
    show.add_argument("id")
    show.add_argument("--analyses", action="store_true")
    read = commands.add_parser("read")
    read.add_argument("id")
    read.add_argument("--first", type=int, default=1)
    read.add_argument("--last", type=int)
    add = commands.add_parser("import")
    add.add_argument("paths", nargs="+", type=Path)
    add.add_argument("--metadata", type=Path)
    add.add_argument("--recursive", action="store_true", help="Include PDFs in subdirectories")
    update = commands.add_parser("update")
    update.add_argument("id")
    update.add_argument("--changes", type=Path, required=True, help="JSON file containing changed fields")
    update.add_argument("--revision", type=int, required=True)
    analysis = commands.add_parser("analysis")
    analysis.add_argument("id")
    analysis.add_argument("--file", type=Path, required=True)
    analysis.add_argument("--revision", type=int, required=True)
    trash = commands.add_parser("trash")
    trash.add_argument("ids", nargs="+")
    trash.add_argument("--reason", required=True)
    trash.add_argument("--retain")
    restore = commands.add_parser("restore")
    restore.add_argument("ids", nargs="+")
    history = commands.add_parser("history")
    history.add_argument("id")
    export = commands.add_parser("export")
    export.add_argument("ids", nargs="+")
    export.add_argument("--output", type=Path)
    bundle = commands.add_parser("export-bundle", help="Export selected documents as a portable share bundle")
    bundle.add_argument("ids", nargs="+")
    bundle.add_argument("--output", type=Path, required=True)
    receive = commands.add_parser("import-bundle", help="Inspect or import a portable share bundle")
    receive.add_argument("path", type=Path)
    group = receive.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="Report conflicts without changing the library")
    group.add_argument("--resolutions", type=Path, help="JSON mapping from bundle key to a conflict resolution")
    return result


def main():
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    argument_parser = parser()
    args = argument_parser.parse_args()
    if args.command is None:
        argument_parser.print_help()
        return
    library = Library(args.library)
    if args.command == "bridge":
        from .bridge import serve
        serve(library)
        return
    try:
        command = args.command
        if command == "stats":
            value = library.stats()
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
            value = library.list(args.status, args.limit, args.offset)
        elif command == "search":
            value = library.search(args.query, args.scope, args.limit, args.offset, args.literal)
        elif command == "show":
            value = library.get(args.id, args.analyses)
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
        print(json.dumps(value, ensure_ascii=False, indent=2))
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
