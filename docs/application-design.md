# PaperMaster application design

Current scope, updated 2026-12-02.

This document describes architecture and behavior. Command syntax and agent workflow are maintained in `docs/agent-usage.md`; dated migration reports are separate.

## Product boundary

PaperMaster is an agent-oriented literature database and a store of source-backed analyses. The Electron interface supports search, bibliographic inspection, stored analyses, page evidence, PDF opening, import, and citation export. Management operations remain in the command-line interface. Subject classification, tagging, project collections, and PDF annotation are outside the application.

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

The Electron renderer displays local application assets. Context isolation and sandboxing are enabled. A preload interface exposes bounded database and native file-dialog operations. The main process permits only read operations through the renderer bridge; import, citation export, PDF opening, and managed-file reveal use dedicated handlers. Original paper text and stored analyses are displayed as text.

The main process starts one packaged Python subprocess and correlates newline-delimited JSON requests by identifier. Invalid requests return errors and keep the connection open. Process failure rejects pending requests. The application uses local files and standard input/output. The command-line interface calls the same operations.

Research agents receive their command reference through the portable `papermaster` skill. `packaging/build_skill.py` builds the skill package from `skill/SKILL.md`, `skill/agents/openai.yaml`, and `docs/agent-usage.md`.

SQLite transactions and write-ahead logging coordinate the desktop subprocess and separate agent processes. Record mutations check the expected revision. Duplicate import requests reuse registered source records.

## Data model

Retained entities are documents, original extracted physical pages, metadata search indexes, original-text search indexes, analysis search indexes, change history, and retrieval terminology settings. Documents have sequential numeric identifiers, bibliographic information, publication-version information, original file paths, source provenance, and active/trash state.

The schema stores documents, pages, stored analyses, change history, settings, and full-text indexes. Current imports accept only bibliographic and provenance fields; organization fields are rejected. Other scientific provenance is preserved.

Original files and extracted page text remain immutable until explicit permanent deletion. Evidence references bind to the original document identifier and physical page. Version replacement selects another imported record, moves the old record to trash, and updates retained-version links; old evidence and stored analysis stay on the original record. A related-version Digital Object Identifier (DOI) remains distinct from the current publication identifier.

Permanent deletion operates only on trashed records and requires explicit confirmation. It removes managed files, records, page evidence, stored analyses, search entries, and document history; original acquisition files and backups remain. Files are staged inside the library while database changes are committed, and restored if the transaction fails. Retained-version references to deleted records are cleared. Metadata JSON objects remain editable through the command-line interface with revision checks and historical values retained; the desktop interface displays them read-only. Identity and file paths remain protected. These edits are independent of current bibliographic fields.

## Retrieval and stored analysis

Search covers bibliographic information, original text, stored analyses, or all sources. Queries apply to the whole database. Results identify their matching source; original-text matches include a physical page and excerpt. The metadata index includes translated titles, abstract translations, and stored summaries for records without a stored analysis; the analysis index covers analysis content fields and excludes JSON keys and provenance fields. `reindex` rebuilds the metadata, original-text, and analysis indexes without changing records or revisions. Query expansion uses the Chinese/English terminology groups retained in the existing library and reports the alternatives; the import command leaves the terminology groups unchanged. Literal queries disable expansion.

The current implementation uses keyword ranking. Source metadata, original abstracts, agent interpretations, source-passage matching, and scientific verification are separate concepts. A stored analysis is an authored interpretation with structured claims, physical-page evidence, and stated reading coverage; original text remains in `pages`.

The agent usage guide requires objective, self-contained analysis that follows the paper's own scope and emphasis; the `analysis` command stores an authored interpretation after checking that it contains an author and summary. `sections` and `details` carry structured claims with physical-page evidence. Current tasks, projects, conversations, and other documents must not determine coverage or emphasis. Task-specific relevance is kept outside the stored analysis. Agents distinguish authors' claims, reported findings, and their own interpretations, and report physical-page evidence, actual reading coverage, and evidence gaps. Scientific objectivity is the agent's responsibility.

The desktop interface permits record inspection, search, stored-analysis and page-evidence display, PDF opening, import, citation export, and managed-file reveal. Bibliographic editing, duplicate inspection, version replacement, removal, and permanent deletion are command-line operations. Displaying an extracted evidence record supports source tracing. PDF navigation and annotation are outside the application.

## Chinese database interface and identifiers

The interface and native menus use Simplified Chinese; source titles and scientific content retain their original language. Search is prioritized at the top of the catalog. The table has a dedicated identifier column; the reading pane keeps the title, actions, and tabs fixed around an independently scrolling content area. The list and search results are paginated. Press F5 to refresh after an agent changes the database. Narrow layouts wrap long titles and metadata while keeping the identifier and year columns visible.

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

Tests verify original-source preservation, physical-page evidence, Chinese/English queries, result continuation, terminology expansion, revision conflicts, repeat import, batch import, batch trash and restore, recoverable cleanup, and stored-analysis history.

Subprocess checks exercise Unicode, embedded newlines, request correlation, invalid-request recovery, persistence, explicit library paths, and clean connection shutdown. The packaged agent executable is checked through its bridge protocol when `PAPERMASTER_TEST_EXECUTABLE` is set. Automated tests cover the Electron process wrapper; renderer and retained-library connection checks are manual. The desktop interface was exercised against the retained library for search, selection, analysis display, empty-state recovery, and read-only operation rejection.
