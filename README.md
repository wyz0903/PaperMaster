# PaperMaster

An Electron desktop database and evidence-backed knowledge store for research agents. The application provides database query and management screens. It does not implement a literature reader, subject classifications, tags, or project collections.

## Run

Open `dist/0.5.0/PaperMaster-win32-x64/PaperMaster.exe`. Keep the entire distribution folder together. It includes Electron and a packaged Python database executable; no separate runtime installation is required.

The independent library defaults to `C:\Users\19557\PaperMasterLibrary`. Supply `--library DIRECTORY` or the `PAPERMASTER_LIBRARY` environment variable to use another database. The same database is accessible from any research project.

The database retains all 1,048 imported records, 21,569 extracted pages, and 877 historical analyses. Eight reviewed preprints remain in recoverable trash. Active counts are 1,040 documents, 21,390 extracted pages, and 869 knowledge records. See `docs/data-cleaning-report.json` for the earlier version-cleaning decisions. The original group-report collection is unchanged.

## Database interface

- Import local PDF files without supplying categories, tags, or project information.
- Query bibliographic information, original page text, agent-generated knowledge, or all sources. Imported terminology expansion is reported; the exact-term option disables it.
- Inspect and edit bibliographic records with revision conflict protection.
- Inspect stored knowledge separately from source abstracts. Source references open an extracted evidence record with its document identifier and physical page.
- Review duplicate candidates and recover removed records from trash.
- Export the selected bibliographic record as BibTeX.
- Use the original-file location action to find a managed source file without an embedded reading interface.
- Press `F5` to refresh after an agent changes the database.

The interface uses Simplified Chinese, including native menus and file dialogs. Search occupies the primary toolbar; document identifiers have a dedicated list column. Record headers, tabs, and management actions stay visible while details scroll independently. The database list and search results are paginated. The interface does not group records by subject or restrict retrieval to a project. Imported source metadata remains available as provenance after removing obsolete organization fields, including their classification provenance and collection-note audit fields. Organization values are also removed from change history, and imports from the original library do not retain them.

## Agent connection

The command-line executable is:

```text
C:\MyProjects\PaperMaster\dist\0.5.0\PaperMaster-win32-x64\resources\papermaster-agent\papermaster-agent.exe
```

A stable launcher at `C:\Users\19557\bin\papermaster.cmd` calls this executable, with a Git Bash-compatible `papermaster` shim in the same directory. Add `C:\Users\19557\bin` to `PATH` to use `papermaster` from any project. Research agents call the command-line interface directly.

`docs/agent-usage.md` is the reviewed instruction file for research agents. Claude Code loads it through the user-level `papermaster` skill; Codex reads the pointer in its global `AGENTS.md`. Both clients use the same commands.

The command-line interface covers status, search, listing, record inspection, original physical-page reading, PDF import, metadata editing, knowledge storage, duplicate discovery, recoverable removal, restoration, history, bibliography export, version replacement, permanent deletion, and emptying trash. All queries cover the whole database unless restricted by a content source. There are no classification or collection arguments.

Import metadata accepts only `title`, `authors`, `year`, `doi`, `venue`, `abstract`, `version_type`, `source_urls`, and `metadata_evidence`. Unknown fields are rejected before an existing-source lookup or file copy. Categories, tags, and project collections are not retained as historical source metadata.

```powershell
papermaster stats
papermaster search 'energy tank' --scope fulltext
papermaster read 0029 --first 4
papermaster import 'C:\Papers\selected.pdf'
```

Commands return JSON except direct BibTeX output. Search reports a matching source and physical page where applicable. `list` and `search` return continuation offsets. `update` and `analysis` require the current record revision and a JSON input file. Inspect `--help` for arguments.

## Document numbering

Document identifiers are four-digit numeric strings, starting at `0001` and expanding beyond four digits when needed. Initial numbering orders active records first by publication year and title, followed by recoverable trash. New imports advance the counter without reusing removed identifiers. The 2026-11-02 migration replaced all 1,048 earlier identifiers, renamed managed files, and migrated original-page relationships, knowledge detail identifiers, retained-version links, search indexes, history, and bibliography keys. Old identifiers are not query aliases. Acquisition paths and quoted source text remain unchanged. The migration report is `docs/renumbering-20261102.json`.

## Knowledge and source records

The SQLite database is authoritative for bibliographic fields, original page text, knowledge records, and change history. Original PDF files are stored separately in `papers/` and are immutable after import. Evidence retains its original document and physical page even when that record is in trash.

New knowledge records include an author and content. Agents should record processing coverage and original-page evidence in that content. Replacing an analysis preserves the previous content and evidence in change history. A historical automated validation label is not scientific verification or a personal reading record.

The agent usage guide (`docs/agent-usage.md`) and the `analysis` command require objective, self-contained paper analysis, organized around the paper's own research question, methods, assumptions, experimental conditions, results, and limitations. Coverage and emphasis must not be selected according to the current task, project, conversation, or other documents in context. Task-specific relevance belongs in the task response, outside the stored analysis. Authors' claims, reported findings, and agent interpretations must be distinguished, with actual reading coverage, evidence gaps, and physical-page references stated. This guidance shapes agent behavior; the database does not automatically verify scientific objectivity.

The `metadata` object returned by document lookup is editable through the `update` command and the expandable JSON editor in the bibliographic form. An edit replaces the entire object and preserves its previous value in history. Document identity and managed/acquisition paths are protected, and organization fields are rejected. Editing this object does not update top-level bibliographic fields; edit those through their dedicated fields. A related preprint identifier in the source snapshot is not necessarily the publisher identifier.

Use **Replace version** to select an already imported replacement by identifier or import a new PDF. Each physical version keeps its own identifier, pages, and analysis. The old record moves to trash and links to the replacement; earlier replacement links follow the newly retained version. The replacement does not inherit old analysis. A newly imported replacement remains available if a later linking operation fails, for example because the old record was concurrently edited.

Current retrieval uses keyword ranking and imported Chinese/English terminology groups. It does not claim semantic retrieval. Existing optical character recognition results and verified text corrections are imported, but a new recognition engine is outside this version.

Trash supports individual permanent deletion and **Empty trash**. These operations require explicit confirmation and remove the selected trashed records, managed PDFs, extracted pages, analysis, search entries, and document history. Old evidence references become invalid. Active records cannot be permanently deleted. Acquisition source files and existing backups remain. The command-line interface requires `--confirm-permanent` and explicit user authorization. Commands are `delete IDS --confirm-permanent`, `empty-trash --confirm-permanent`, and `replace OLD_ID NEW_ID --revision REVISION`.

For a complete manual backup, close the desktop application and all agent connections and copy the entire independent library directory. The database is not a disposable index.

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e . pyinstaller
npm.cmd ci
node node_modules\electron\install.js
npm.cmd start
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests\backend.test.cjs
.\build.ps1
```

The Electron main process uses a local JSON-lines connection to the same Python operations exposed to agents. The renderer has context isolation and sandboxing enabled, without direct Node.js or filesystem access. No web server or network port is opened.

`packaging/backend.spec` packages the database executable. `packaging/package-electron.cjs` packages the Electron application and includes that executable. The application no longer depends on Qt or PySide6. Upstream dependency licenses retain their respective terms.
