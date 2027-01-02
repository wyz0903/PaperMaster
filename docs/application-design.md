# PaperMaster 1.10.1 application design

PaperMaster stores original research documents and retrieves evidence for research agents. The agent formulates the question, inspects the returned pages and interprets the evidence for the current task. The desktop and command line use the same library operations.

## Document identity and storage

SQLite schema 6 stores document versions, bibliographic fields, physical pages and changes. A managed file is immutable. Identical bytes reuse a record. Replacing a document by identifier retains the earlier record and its pages in the recycle bin. Permanent deletion requires separate confirmation. Metadata edits use the current revision.

The first writable open upgrades schema 5 in one transaction. It removes external file locations from documents, import snapshots and change history while retaining relative library locations, publication links and page evidence. Read-only queries require schema 6. Backup and restore can copy schema 5 without upgrading the source. Other schema versions are rejected.

## Page text and retrieval

Physical page numbers start at one. Import extracts the embedded text once per page in file order. Each stored page has a text source. The same page supplies the desktop reader, command-line reader, full-text index, semantic passages and literal checks. The original file remains available for visual checks of reading order, equations, tables and recognized text.

- `search` matches terms or phrases in bibliographic fields and page text. An exact result can include the page number, extraction method and an excerpt.
- `retrieve` ranks bibliographic fields and overlapping passages with lexical search and local English retrieval models. The derived index tracks the source identity, bibliographic data and pages with alternative text sources. Reindexing only requires embedding affected papers. A query reports pending coverage while the index builds.
- `read` returns up to 20 consecutive physical pages. A page identifier links an excerpt to the document version and page number. Reading and retrieval flag pages with fewer than 80 non-whitespace characters.

### Evidence selection

The agent chooses the reading scope from the user's question. `outline ID --sections-only` lists headings and page ranges. `read ID --section SECTION_ID` returns the selected section and its subsections. For complete papers, the optional [full-text review procedure](agent-usage.md#full-text-review) tracks batches, quotations and source versions. The [reading budget study](reading-budget.md) explains the batch size and measurement limits.

The derived structure index records section titles, block types and source offsets per document. Updating it reuses existing passage vectors. During retrieval the selected papers supply their original page text. The local ranker scores nearby terms, their frequency in the paper, matching headings, captions, equation labels and the prior passage ranking. For matching, it expands typographic ligatures and joins words split across lines. Character positions map back to the stored text. Literal checks use only whitespace normalization and case-insensitive matching.

When a question asks several explicit subquestions, each can contribute a separate candidate list. The same local cross-encoder scores multiple windows from a page with their section context. Selection covers distinct subquestions before adding more pages. Each excerpt points to an anchor block and can extend beyond it. Retrieval resolves visual identifiers for the leading paper and for explicitly requested papers when the evidence suggests a visual reference. Layout detection runs on demand.

## Original document structure

Import uses the same text page for the original text and the article heading layout. The first three physical pages can include cover sheets. The importer checks the embedded title and creators against page text, uses printed name order when unambiguous and reads publication details from issue headings, embedded publication fields and meeting notices. A dated preprint stamp can supply the repository name and version year when no publication venue is available. The import snapshot carries the field sources, physical page numbers and labeled keywords. Explicit input fields take precedence. Catalog edits are revision checked and update the search index independently of the import snapshot.

The command line derives structure on demand. Section titles use bookmarks matched to physical page text, numbered headings and common section names. A section ends before the next peer or ancestor. Document identifiers, physical page numbers and zero-based character offsets identify the original text. Block and region identifiers refer to the current parser output. A parser upgrade expires only the derived structure entries. Retrieval rebuilds missing entries for selected papers when excerpts are requested. Explicit indexing processes all missing entries.

PDF import, the desktop reader and the command-line outline use the same abstract extractor. It locates a labeled span on one of the first three physical pages and preserves its exact source offsets. PDF import uses the page text already in memory. If the caller omitted the abstract, the catalog stores a reflowed copy and the import snapshot records its location. The reader derives its copy from the stored pages, including for earlier imports. The outline returns the exact text. Both reads leave catalog fields and revisions unchanged.

Paragraphs follow stored text order. File-order blocks supply geometry only when their text aligns with the stored source. Adjacent lines and columns can share one block. A continued sentence separated by a caption or a page break can link two spans with independent source locations. Recognized and corrected text retain their provenance without borrowing coordinates from other text. A page outline omits paragraph fragments inside detected figures, tables and equations. Full page reads retain them.

Page outlines and region reads use PyMuPDF Layout locally. Caption positions, image panels, vector drawings, horizontal rules and equation labels refine the model regions. Table reads include the detected grid and any inferred row groups separately. The original rendered image remains available even if the grid is empty. A full page or a manual crop bypasses the layout model. Images are written to a new file with a maximum side length of 4,096 pixels. These operations leave search rankings, source records and share bundles unchanged.

## Exchange and recovery

Version 3 share bundles contain original files, portable bibliographic data and pages. On import the application checks the file and page count, extracts embedded text from the received file and preserves recognized text and verified corrections. Identical files can fill missing bibliographic fields. Distinct versions can be kept as separate records.

A full backup copies the database and managed files into an empty directory. Recovery uses a separate directory. The passage index is derived and can be rebuilt.

## Desktop connection

The Electron renderer uses context isolation and sandboxing. A preload interface exposes bounded operations. The main process owns native dialogs and passes requests to one Python process over standard input and output. The [command reference](agent-usage.md) describes the corresponding agent operations.
