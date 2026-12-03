# PaperMaster application design

Current scope, updated 2026-12-03.

This document describes architecture and behavior. Command syntax and agent workflow are maintained in `docs/agent-usage.md`; dated migration reports are separate.

## Product boundary

PaperMaster is an agent-oriented literature database and a store of source-backed analyses. The Electron interface supports search, bibliographic inspection, stored analyses, page evidence, PDF opening, import, citation export, and team share bundles. Management operations remain in the command-line interface; sharing is available in both interfaces. Subject classification, tagging, project collections, and PDF annotation are outside the application.

Team share bundles exchange selected documents and analyses between independent local libraries. They are portable files transferred through existing channels; they do not provide a shared database, live synchronization, cross-library search, or a server.

All documents share one independent database. Research intent is expressed through the current query and selected evidence. Bibliographic fields such as publication year describe records and leave subject categories outside the schema.

## Architecture

```mermaid
flowchart TD
    Interface[Electron reading interface] --> Main[Electron main process]
    Main --> Connection[Local JSON-lines subprocess connection]
    Connection --> Operations[Python library operations]
    Agents[Research agents] --> AgentInterfaces[Command line interface]
    AgentInterfaces --> Operations
    Operations --> Database[SQLite records, source text, and stored analyses]
    Operations --> Sources[Managed original documents]
```

The Electron renderer displays local application assets. Context isolation and sandboxing are enabled. A preload interface exposes bounded database and native file-dialog operations. The main process permits only read operations through the renderer bridge; import, citation export, share-bundle export, share-bundle inspection and import, PDF opening, and managed-file reveal use dedicated handlers. The renderer cannot supply an arbitrary bundle path to the import handler; the main process caches the path selected during inspection. Original paper text and stored analyses are displayed as text.

The main process starts one packaged Python subprocess and correlates newline-delimited JSON requests by identifier. Invalid requests return errors and keep the connection open. Process failure rejects pending requests. The application uses local files and standard input/output. The command-line interface calls the same operations.

Research agents receive their command reference through the portable `papermaster` skill. `packaging/build_skill.py` builds the skill package from `skill/SKILL.md`, `skill/agents/openai.yaml`, and `docs/agent-usage.md`.

SQLite transactions and write-ahead logging coordinate the desktop subprocess and separate agent processes. Record mutations check the expected revision. Duplicate import requests reuse registered source records.

## Data model

Retained entities are documents, original extracted physical pages, stored analyses, metadata search indexes, original-text search indexes, analysis search indexes, change history, and retrieval terminology settings. Documents have sequential numeric identifiers, bibliographic information, publication-version information, original file paths, source provenance, a managed-file fingerprint, and active/trash state.

The schema version is 2. The `documents` table stores authoritative top-level bibliographic columns and `file_sha256`, the SHA-256 (Secure Hash Algorithm 256-bit) digest of the managed PDF. `documents.metadata` is a provenance and audit snapshot; it is not authoritative for top-level bibliographic fields. The `analyses` table stores one row per authored analysis with document identifier, author, content JSON, source fingerprint, origin (`local`, `shared`, or `legacy`), and creation and update timestamps. Multiple authors, and multiple analyses from the same author after sharing, coexist under one document. A local save updates the newest non-shared analysis from the same author; a local save with a different author adds a row. Bundle import can add shared rows, including another row from the same author when both are kept. The source fingerprint binds an analysis to one physical PDF, so its page evidence is never attached to a different file. Current imports accept only bibliographic and provenance fields; organization fields are rejected. Other scientific provenance is preserved.

The first open of a pre-migration library runs a one-way transaction that adds `file_sha256`, creates `analyses`, inserts one legacy analysis row for every non-empty `documents.analysis` value, rebuilds the analysis index with one row per analysis, drops the old column, and sets `schema_version = 2`. Migration is idempotent. A second open does not duplicate analyses or rebuild indexes. Legacy analyses without an author retain an empty author; their source fingerprint comes from the stored PDF digest when present.

Original files and extracted page text remain immutable until explicit permanent deletion. Evidence references bind to the original document identifier and physical page. Version replacement selects another imported record, moves the old record to trash, and updates retained-version links; old evidence and stored analysis stay on the original record. A related-version Digital Object Identifier (DOI) remains distinct from the current publication identifier.

Permanent deletion operates only on trashed records and requires explicit confirmation. It removes managed files, records, page evidence, stored analyses, search entries, and document history; original acquisition files and backups remain. Files are staged inside the library while database changes are committed, and restored if the transaction fails. Retained-version references to deleted records are cleared. Metadata JSON objects remain editable through the command-line interface with revision checks and historical values retained; the desktop interface displays them read-only. Identity and file paths remain protected. These edits are independent of current bibliographic fields.

## Retrieval and stored analysis

Search covers bibliographic information, original text, stored analyses, or all sources. Queries apply to the whole database. Results identify their matching source; original-text matches include a physical page and excerpt; analysis matches include the matching analysis identifier and author. The metadata index includes translated titles, abstract translations, and stored summaries for records without any stored analysis; the analysis index contains one entry per analysis and excludes JSON keys and provenance fields. `reindex` rebuilds the metadata, original-text, and per-analysis indexes without changing records or revisions. `stats` reports distinct analyzed active documents and the total number of analyses on active documents. Query expansion uses the Chinese/English terminology groups retained in the existing library and reports the alternatives; the import command leaves the terminology groups unchanged. Literal queries disable expansion.

The current implementation uses keyword ranking. Source metadata, original abstracts, agent interpretations, source-passage matching, and scientific verification are separate concepts. A stored analysis is an authored interpretation with structured claims, physical-page evidence, and stated reading coverage; original text remains in `pages`. Analyses from different authors are shown together in the reading pane, with origin labels for shared and legacy records.

The agent usage guide requires objective, self-contained analysis that follows the paper's own scope and emphasis; the `analysis` command stores an authored interpretation after checking that it contains an author and summary. `sections` and `details` carry structured claims with physical-page evidence. Current tasks, projects, conversations, and other documents must not determine coverage or emphasis. Task-specific relevance is kept outside the stored analysis. Agents distinguish authors' claims, reported findings, and their own interpretations, and report physical-page evidence, actual reading coverage, and evidence gaps. Scientific objectivity is the agent's responsibility.

The desktop interface permits record inspection, search, stored-analysis and page-evidence display, PDF opening, import, citation export, and managed-file reveal. Bibliographic editing, duplicate inspection, version replacement, removal, and permanent deletion are command-line operations. Displaying an extracted evidence record supports source tracing. PDF navigation and annotation are outside the application.

## Sharing between libraries

A share bundle is one ZIP archive with the `.papermaster` extension:

```text
manifest.json
documents/<pdf_sha256>.json
pdfs/<pdf_sha256>.pdf
```

The manifest lists each bundle key, its title, analysis count, and the document and PDF member names. Each document file contains the sanitized bibliographic record, sanitized metadata snapshot, physical pages, and every stored analysis with author, content, canonical content hash, source fingerprint, and timestamps. Bundle keys are the SHA-256 digest of the managed PDF file.

Export requires active documents with managed PDFs inside `papers/`, hashes the actual files, includes all analyses, and writes through a temporary file followed by `os.replace`. It removes document identifiers and local paths from the record and recursively from metadata and analysis content, and removes organization fields. Scientific provenance such as source URLs, metadata evidence, DOI verification, abstract translations, optical character recognition fields, and text corrections remains. Two documents with the same PDF fingerprint cannot be exported in one bundle.

Import validates the ZIP structure before reading document data. It accepts only the expected member names and rejects absolute paths, drive letters, backslashes, parent-directory segments, duplicate members, encrypted members, symbolic links, and directory members. Size limits bound the manifest, each document, each PDF, and the uncompressed total. The manifest format and version, JSON shapes, page numbering, analysis content hashes, and source fingerprints must be valid. Each PDF digest must match its bundle key, and the physical page count must match the page list. A PDF is streamed to `papers/<newid>.pdf.part`, verified, and then renamed into place; member names are never used as extraction paths. Per-document failures are reported, partial files are removed, and a failed database insert unlinks the copied file.

The desktop catalog keeps a checked set independent of the reading selection. A checkbox column and a select-visible control build the set for the current page; a select-all control adds every document in the current view across pages. The selection bar exports only the checked identifiers. The rail action and one File menu entry export all active documents; another File menu entry exports the checked set. The import dialog is a native modal element that summarizes new, same-file, same-paper, possible-duplicate, and unreadable records; each duplicate shows its analysis additions, analysis conflicts, metadata fills, and metadata differences with a resolution control. The main process caches the bundle path selected during inspection; the renderer cannot supply an arbitrary path to the import operation. Share export and import block application close until the operation finishes.

`inspect_bundle` is read-only. It matches active documents in this order:

1. Equal `file_sha256` identifies the same physical file.
2. Equal normalized primary DOI, or equal normalized title and year, identifies the same paper stored as a different file.
3. Equal normalized title with a different or missing year identifies a possible duplicate.

Conflict resolutions preserve the distinction between a shared analysis and the physical document it interprets. `keep-shared` is valid only for the same file; a different-file match can only be skipped or imported as a separate active record. Shared analyses are never attached to a different PDF. The resolution semantics are documented in `docs/agent-usage.md`.

An incoming analysis is identical when its author and canonical content hash both match an existing analysis; it is skipped. Canonical content hashing uses compact, key-sorted JSON after removing the same local-only keys used by export. Bibliographic merging compares only the top-level fields `title`, `authors`, `year`, `doi`, `venue`, `abstract`, and `version_type`. Empty local values are filled; non-empty local values are retained and reported as differences. Metadata objects are provenance snapshots and are never deep-merged. A matched document receives one revision increment per import, and a repeated import without changes is idempotent.

## Chinese database interface and identifiers

The interface and native menus use Simplified Chinese; source titles and scientific content retain their original language. Search is prioritized at the top of the catalog. The table has a checkbox column for share selection, a dedicated identifier column, and a year column; the reading pane keeps the title, actions, and tabs fixed around an independently scrolling content area. The list and search results are paginated, and the checked set is retained across search, pagination, and refresh. A select-all control adds every result in the current view, not only the visible page. The analysis tab stacks every stored analysis with its author, date, origin, claims, and evidence links. Press F5 to refresh after an agent changes the database. Narrow layouts wrap long titles and metadata while keeping the selection, identifier, and year columns visible.

Document identifiers are sequential numeric strings. The 2026-11-02 migration established `0001` through `1048` for the documents present at that time; later imports continue from the next number and removed numbers stay unused. Query only the current identifiers. The migration preserved acquisition paths, page text, and evidence quotations. The dated migration report records verification.

## Existing data

The library was created by the 2026-11-02 migration and continues to receive imports and analyses. Run `papermaster stats` for current totals; review current duplicate candidates with `papermaster duplicates`. Dated migration decisions and measurements are listed under Historical reports.

The live library migrated to schema version 2 on 2026-12-03 with 1,185 active documents, 9 trashed documents, 889 stored analyses (881 active and 8 trashed), and 1,048 stored PDF fingerprints. The pre-migration database backup is `PaperMasterLibrary\.backups\before-sharing-20261203T1345Z.sqlite3`. The 0.5.0 distribution and older database backups were moved to the Windows Recycle Bin on 2026-12-03; the command wrappers and desktop shortcut target 0.6.0.

Imported optical character recognition results and visually verified text corrections retain their provenance. Stored analyses from the earlier library remain attached to their original versions, and replacement stored analyses preserve previous content in history. Dated migration reports are listed under Historical reports.

## Historical reports

Dated migration reports record past states. Use `papermaster stats` for current totals.

- `data-cleaning-report.json`: version-cleaning decisions and unresolved duplicate candidates.
- `renumbering-20261102.json`: identifier migration verification.
- `organization-purge-20261102.json`: organization-field purge verification across the library and its backups.
- `metadata-cleanup-20261202.json`: removal of defensive metadata prose and the unused organization purge setting.

## Validation

Tests verify original-source preservation, physical-page evidence, Chinese/English queries, result continuation, terminology expansion, revision conflicts, repeat import, batch import, batch trash and restore, recoverable cleanup, multiple analyses from different authors, same-author updates, stored-analysis history, schema migration, share-bundle export layout and sanitization, new-document import, same-file resolutions, same-author analysis conflicts, identical-analysis skipping, metadata filling, different-file separate import, idempotent re-import, resolution validation, ZIP traversal, duplicate members, symbolic links, format versions, invalid content hashes, PDF digest mismatches, page-count mismatches, and cleanup of partial files.

Subprocess checks exercise Unicode, embedded newlines, request correlation, invalid-request recovery, persistence, explicit library paths, share operations, and clean connection shutdown. The packaged agent executable is checked through its bridge protocol when `PAPERMASTER_TEST_EXECUTABLE` is set. Automated tests cover the Electron process wrapper; renderer and retained-library connection checks are manual. The desktop catalog selection, export, inspection, conflict dialog, resolution application, and multiple-analysis display were exercised against a disposable library.
