# PaperMaster application design

Release 0.9.2, updated 2026-12-17. See [the development plan](roadmap.md) for upcoming work.

This document describes architecture and behavior. Command syntax and agent workflow are maintained in `docs/agent-usage.md`; dated migration reports are separate.

## Product boundary

PaperMaster stores one local library shared across projects. Research agents search, read physical pages, and manage records through the command line. The Electron application provides a Simplified Chinese catalog, evidence inspection, import, citation export, and exchange of selected papers between independent libraries.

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

SQLite transactions and write-ahead logging coordinate the desktop subprocess and separate agent processes. Record mutations check the expected revision. Imports compare file content and repeat the check inside the write transaction. Identical files reuse the existing record and report its status. A new version at the same acquisition path receives a new identifier and reports the previous active identifier.

## Data model

Retained entities are documents, original extracted physical pages, stored analyses, metadata search indexes, original-text search indexes, analysis search indexes, change history, and retrieval terminology settings. Documents have sequential numeric identifiers, bibliographic information, publication-version information, original file paths, source provenance, a managed-file fingerprint, and active/trash state.

The schema version is 3. The `documents` table stores authoritative top-level bibliographic columns and `file_sha256`, the SHA-256 (Secure Hash Algorithm 256-bit) digest of the managed PDF. `documents.metadata` is a provenance and audit snapshot; it is not authoritative for top-level bibliographic fields. The `analyses` table stores one row per authored analysis with document identifier, author, content JSON, source fingerprint, origin (`local`, `shared`, or `legacy`), and creation and update timestamps. Multiple authors, and multiple analyses from the same author after sharing, coexist under one document. A local save updates the newest non-shared analysis from the same author; a local save with a different author adds a row. Bundle import can add shared rows, including another row from the same author when both are kept. The source fingerprint binds an analysis to one physical PDF, so its page evidence is never attached to a different file. Current imports accept only bibliographic and provenance fields; organization fields are rejected. Other scientific provenance is preserved.

The first open migrates single-analysis records to the analyses table and rebuilds the analysis index if required. Schema 3 replaces the unique acquisition path index with a nonunique index. Opening an up-to-date library leaves its settings unchanged. The maintenance command `verify-sources` fills missing document and analysis fingerprints after matching the complete ordered physical-page text. Unresolved records retain their previous values.

Original files and extracted page text remain immutable until explicit permanent deletion. Evidence references bind to the original document identifier and physical page. Version replacement selects another imported record, moves the old record to trash, and updates retained-version links; old evidence and stored analysis stay on the original record. A related-version Digital Object Identifier (DOI) remains distinct from the current publication identifier.

Permanent deletion operates only on trashed records and requires explicit confirmation. It removes managed files, records, page evidence, stored analyses, search entries, and document history; original acquisition files and backups remain. Files are staged inside the library while database changes are committed, and restored if the transaction fails. Retained-version references to deleted records are cleared. Metadata JSON objects remain editable through the command-line interface with revision checks and historical values retained; the desktop interface displays them read-only. Identity and file paths remain protected. These edits are independent of current bibliographic fields.

## Library inspection and recovery

The maintenance commands open existing source databases read-only and skip schema initialization. The diagnostic compares managed files against recorded fingerprints, checks analysis sources, page numbers, structured evidence identifiers, and quotations, and compares stored index rows with tokenized source records. Quotation comparison uses Unicode compatibility decomposition and ignores whitespace. Nested historical findings can carry lists of physical pages.

Index repair runs in a single transaction. A record-level failure identifies the affected document and rolls back the rebuild. Source verification fills missing fingerprints after a complete page-text match. Both repairs require separate commands.

Backup and restore take a SQLite snapshot, copy the managed papers into a staging directory, and publish the completed directory at an empty destination. Run the diagnostic on the restored directory before using it. Acquisition files and older backups remain in their original locations.

## Retrieval and stored analysis

List and search share a predicate for import age, record status, and analysis availability. The import window covers the preceding number of 24-hour periods. Recent lists sort by descending import time and identifier. Search selects one match per document, preferring bibliography matches and then ranking by score. Equal scores use document identifiers for stable pagination. Within a record, tied page and analysis matches prefer the physical page, then the lowest page or analysis identifier.

Each page reports the exact filtered count and continuation offset from the same database snapshot. The desktop catalog requests the columns needed for display. Selecting all filtered records uses identifier strings. Exporting the entire library selects all active identifiers independently of the filters.

Field selection loads the requested record columns and optional counts. Only excerpt requests retrieve matching source text. A batch show operation reads the requested records and optional analyses in one transaction and restores the requested order. Missing identifiers appear separately in the batch response.

Search covers bibliographic information, original text, stored analyses, or all sources. Search applies to active records within the requested filters. Default results identify their matching source. Original-text matches include a physical page and excerpt. Analysis matches include the analysis identifier and author. The metadata index includes translated titles, abstract translations, and stored summaries for records without any stored analysis; the analysis index contains one entry per analysis and excludes JSON keys and provenance fields. `reindex` rebuilds the metadata, original-text, and per-analysis indexes without changing records or revisions. `stats` reports distinct analyzed active documents and the total number of analyses on active documents. Query expansion uses the Chinese/English terminology groups retained in the existing library and reports the alternatives; the import command leaves the terminology groups unchanged. Literal queries disable expansion. Ranking and deduplication precede excerpt generation. Only the current result page loads the source text for excerpts.

Phrase matching requires adjacent tokens after normalization. Field matching uses a fixed set of bibliographic columns and checks the token sequence or term set inside the selected field. Both modes bypass terminology expansion. The optional evidence ranking keeps bibliographic matches in bibliographic score order while selecting a matching physical page when available. For records without a bibliographic match it prefers page matches to analysis matches. A physical page identifier maps directly to the read command.

The current implementation uses keyword ranking. Source metadata, original abstracts, agent interpretations, source-passage matching, and scientific verification are separate concepts. A stored analysis is an authored interpretation with structured claims, physical-page evidence, and stated reading coverage; original text remains in `pages`. Analyses from different authors are shown together in the reading pane, with origin labels for shared and legacy records.

Saved analyses identify an author and summarize the paper. New evidence references in sections and details must use physical pages of the current document. The [command reference](agent-usage.md) describes how to record study conditions, findings, and limitations.

The desktop interface permits record inspection, search, stored-analysis and page-evidence display, PDF opening, import, citation export, and managed-file reveal. Bibliographic editing, duplicate inspection, version replacement, removal, and permanent deletion are command-line operations. Displaying an extracted evidence record supports source tracing. PDF navigation and annotation are outside the application.

## Sharing between libraries

A share bundle is one ZIP archive with the `.papermaster` extension:

```text
manifest.json
documents/<pdf_sha256>.json
pdfs/<pdf_sha256>.pdf
```

The manifest lists each bundle key, its title, analysis count, and the document and PDF member names. Each document file contains the sanitized bibliographic record, sanitized metadata snapshot, physical pages, and every stored analysis with author, content, canonical content hash, source fingerprint, and timestamps. Bundle keys are the SHA-256 digest of the managed PDF file.

Export streams the managed files of active records into a temporary archive. The bytes written must match the stored file fingerprint and each analysis must refer to that file. Export selects bibliographic and scientific provenance fields, removes local paths from structured fields, and preserves quotations. Structured detail and page references are stored relative to the paper. The receiving library supplies its own document identifier on insertion or merge. Duplicate file selections fail before the output is replaced.

Import validates the ZIP structure before reading document data. It accepts only the expected member names and rejects absolute paths, drive letters, backslashes, parent-directory segments, duplicate members, encrypted members, symbolic links, and directory members. Size limits bound the manifest, each document, each PDF, and the uncompressed total. The manifest format and version, JSON shapes, page numbering, analysis content hashes, and source fingerprints must be valid. Each PDF digest must match its bundle key, and the physical page count must match the page list. A PDF is streamed to `papers/<newid>.pdf.part`, verified, and then renamed into place; member names are never used as extraction paths. Per-document failures are reported, partial files are removed, and a failed database insert unlinks the copied file.

The desktop catalog keeps a checked set independent of the reading selection. A checkbox column and a select-visible control build the set for the current page; a select-all control adds every document in the current view across pages. The selection bar exports only the checked identifiers. The rail action and one File menu entry export all active documents; another File menu entry exports the checked set. The import dialog is a native modal element that summarizes new, same-file, same-paper, possible-duplicate, and unreadable records; each duplicate shows its analysis additions, analysis conflicts, metadata fills, and metadata differences with a resolution control. The main process caches the bundle path selected during inspection; the renderer cannot supply an arbitrary path to the import operation. Share export and import block application close until the operation finishes. A “帮助 → Agent 技能” dialog shows the bundled skill package and PaperMaster executable paths, displays a copyable installation prompt for Claude Code or Codex, and copies the prompt through the main process; the skill package is included in the application resources.

`inspect_bundle` is read-only. It matches active documents in this order:

1. Equal `file_sha256` identifies the same physical file.
2. Equal normalized primary DOI, or equal normalized title and year, identifies the same paper stored as a different file.
3. Equal normalized title with a different or missing year identifies a possible duplicate.

Each decision specifies the local identifier and revision returned by inspection. The importer checks both before applying a decision. A same-file merge checks the revision again under the write lock and verifies the managed file. A different version can be imported separately or skipped.

An incoming analysis is identical when its author and canonical content hash both match an existing analysis; it is skipped. Canonical content hashing uses compact, key-sorted JSON after removing the same local-only keys used by export. Bibliographic merging compares only the top-level fields `title`, `authors`, `year`, `doi`, `venue`, `abstract`, and `version_type`. Empty local values are filled; non-empty local values are retained and reported as differences. Metadata objects are provenance snapshots and are never deep-merged. A merge increments the revision once if it changes the record. A new preview supplies the revision for a subsequent decision.

## Chinese database interface and identifiers

The interface and native menus use Simplified Chinese; source titles and scientific content retain their original language. Search is prioritized at the top of the catalog. The table has a checkbox column for share selection, a dedicated identifier column, and a year column; the reading pane keeps the title, actions, and tabs fixed around an independently scrolling content area. The list and search results are paginated, and the checked set is retained across search, pagination, and refresh. A select-all control adds every result in the current view, not only the visible page. The analysis tab stacks every stored analysis with its author, date, origin, claims, and evidence links. Press F5 to refresh after an agent changes the database. Narrow layouts wrap long titles and metadata while keeping the selection, identifier, and year columns visible.

Document identifiers are sequential numeric strings. The 2026-11-02 migration established `0001` through `1048` for the documents present at that time; later imports continue from the next number and removed numbers stay unused. Query only the current identifiers. The migration preserved acquisition paths, page text, and evidence quotations. The dated migration report records verification.

## Existing data

The library was created by the 2026-11-02 migration and continues to receive imports and analyses. Run `papermaster stats` for current totals; review current duplicate candidates with `papermaster duplicates`. Dated migration decisions and measurements are listed under Historical reports.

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
