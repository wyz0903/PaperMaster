"""Serve the Electron application's bounded local database operations."""
import json
import sqlite3
import sys

from .library import Library


OPERATIONS = {
    "stats", "list", "search", "discover", "get", "read", "import_pdf", "update", "save_analysis",
    "duplicates", "trash", "restore", "history", "export_bibtex", "export_bundle", "replace_document",
    "delete_documents", "empty_trash", "inspect_bundle", "import_bundle",
}


def serve(library: Library):
    for line in sys.stdin:
        request_id = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or "id" not in request:
                raise ValueError("A request object with an id is required.")
            request_id = request["id"]
            arguments = request.get("arguments", {})
            if not isinstance(arguments, dict):
                raise ValueError("Request arguments must be an object.")
            operation = request["operation"]
            if operation not in OPERATIONS:
                raise ValueError("Unknown library operation.")
            result = getattr(library, operation)(**arguments)
            response = {"id": request_id, "result": result}
        except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as error:
            response = {"id": request_id, "error": str(error)}
        print(json.dumps(response, ensure_ascii=False, separators=(",", ":")), flush=True)
