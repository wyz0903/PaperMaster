# PaperMaster application design

Current scope, updated 2026-11-02.

## Product boundary

PaperMaster is an agent-oriented literature database and a store of source-backed knowledge. Electron supplies database query and management screens. There is no embedded literature reader, subject classification, tag system, or project collection.

All documents share one independent database. Research intent is expressed through the current query and selected evidence, rather than a predetermined subject hierarchy. Bibliographic filters such as publication year and content sources describe records; they do not create subject categories.

## Architecture

```mermaid
flowchart TD
    Interface[Electron database manager] --> Main[Electron main process]
    Main --> Connection[Local JSON-lines subprocess connection]
    Connection --> Operations[Python library operations]
    Agents[Research agents] --> AgentInterfaces[Command line interface]
    AgentInterfaces --> Operations
    Operations --> Database[SQLite records, source text, and knowledge]
    Operations --> Sources[Managed original documents]
```

The Electron renderer displays local application assets. Context isolation and sandboxing are enabled; Node.js integration is disabled. A preload interface exposes bounded database and native file-dialog operations. Original paper text and analysis are displayed as text rather than executable markup.

The main process starts one packaged Python subprocess and correlates newline-delimited JSON requests by identifier. Invalid requests return errors without ending the connection. Process failure rejects pending requests. No network port or extra database service is required. The command-line interface calls the same operations.

SQLite transactions and write-ahead logging coordinate the desktop subprocess and separate agent processes. Record mutations check the expected revision. Duplicate import requests reuse registered source records.

## Data model

Retained entities are documents, original extracted physical pages, metadata search indexes, original-text search indexes, knowledge search indexes, change history, and retrieval terminology settings. Documents have sequential numeric identifiers, bibliographic information, publication-version information, original file paths, source provenance, and active/trash state.

There are no classification columns, collection tables, or membership relationships. The existing database is migrated transactionally: organization tables and the active tag column are removed, and the metadata index is rebuilt without label text. Obsolete organization fields, classification provenance, and collection-note audit fields are removed from imported metadata and change history without retaining their values. Original-library imports apply the same removal. Other scientific provenance is preserved.

Original files and extracted page text remain immutable until explicit permanent deletion. Evidence references bind to the original document identifier and physical page. Version replacement selects another imported record, moves the old record to trash, and updates retained-version links without transferring old evidence or analysis. A related-version Digital Object Identifier (DOI) remains distinct from the current publication identifier.

Permanent deletion operates only on trashed records and requires explicit confirmation. It removes managed files, records, page evidence, analysis, search entries, and document history; original acquisition files and backups remain. Files are staged inside the library while database changes are committed, and restored if the transaction fails. Retained-version references to deleted records are cleared. Metadata JSON objects are editable with revision checks and historical values retained, while identity and file paths remain protected. These edits are independent of current bibliographic fields.

## Retrieval and knowledge

Search covers bibliographic information, original text, knowledge, or all sources. There is no subject or project restriction. Results identify their matching source; original-text matches include a physical page and excerpt. Query expansion uses imported Chinese/English terminology groups and reports the alternatives. Literal queries disable expansion.

The current implementation uses keyword ranking. Semantic retrieval is not implemented. Source metadata, original abstracts, agent interpretations, source-passage matching, and scientific verification are separate concepts. A knowledge record is an authored interpretation with evidence and processing coverage, not a statement that the user has read a paper.

The agent usage guide and the analysis-storage command require objective, self-contained analysis that follows the paper's own scope and emphasis. Current tasks, projects, conversations, and other documents must not determine coverage or emphasis. Task-specific relevance is kept outside the stored paper analysis. Agents distinguish authors' claims, reported findings, and their own interpretations, and report physical-page evidence, actual reading coverage, and evidence gaps. The database does not automatically judge scientific objectivity.

The database interface permits record inspection, bibliographic editing, import, citation export, duplicate inspection, recoverable removal, and evidence inspection. Displaying an extracted evidence record supports source tracing; there are no PDF reading, navigation, or annotation features.

## Chinese database interface and identifiers

The interface and native menus use Simplified Chinese; source titles and scientific content retain their original language. Search is prioritized in the toolbar. The table has a dedicated identifier column, while the detail header, tabs, and management actions remain fixed around an independently scrolling content area. Narrow layouts omit the publication column while preserving the full bibliographic field in record details.

All current identifiers were replaced with `0001` through `1048`. Active documents were numbered first by publication year and title; recoverable trash follows. New document imports receive the next number without recycling removed numbers. The migration updates primary and foreign keys, managed filenames, internal metadata and knowledge identifiers, source evidence identifiers, retained-version links, indexes, history, and generated citation keys. Original acquisition paths, page text, and evidence quotations remain unchanged. No lookup aliases for old identifiers are retained. A database snapshot is created before migration; failed file/database changes are rolled back together. The dated migration report records verification counts.

## Existing data

The independent library is `C:\Users\19557\PaperMasterLibrary`. It retains 1,048 original document records, 21,569 extracted pages, and 877 historical analyses. Eight reviewed preprints are in recoverable trash, leaving 1,040 active records and 869 active knowledge records. Two duplicate candidate groups remain unresolved. The original group-report project has not been changed.

Imported optical character recognition results and visually verified text corrections retain their provenance. Historical analyses remain attached to their original versions, and replacement analyses preserve previous content in history. The earlier version-cleaning report remains in `data-cleaning-report.json`.

## Validation

Tests verify original-source preservation, physical-page evidence, Chinese/English queries, result continuation, terminology expansion, revision conflicts, repeat import, recoverable cleanup, knowledge history, and transactional removal of organization fields without losing scientific records.

Subprocess checks exercise Unicode, embedded newlines, request correlation, invalid-request recovery, persistence, explicit library paths, and clean connection shutdown. The packaged agent executable is checked through its command-line interface. Electron verification checks the database interface and its connection to the same retained library.
