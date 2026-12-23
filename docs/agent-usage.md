# PaperMaster 1.0 command reference

Run `papermaster --version` and `papermaster library status` to identify the executable and database. PowerShell can use `& $env:PAPERMASTER_EXE`. Keep leading zeros in document identifiers. Use `--library DIRECTORY` before the command to override `PAPERMASTER_LIBRARY` or the default directory `%USERPROFILE%\PaperMasterLibrary`.

## Retrieval

| Information needed | Command |
| --- | --- |
| Relevant papers | `retrieve "English research question" --evidence 0` |
| Original evidence | `retrieve "question" --paper ID --require "exact text"` |
| Surrounding pages | `read ID --first N --last M` |
| Known terms | `search "terms" --scope fulltext --phrase` |
| Current catalog | `search --recent 7 --without-analysis --ids-only` |
| Bibliographic fields | `show ID... --fields title,authors,year,doi,revision` |
| Structured findings | `findings ID "English question"` |

Use the original question with `retrieve`. Add `--problem`, `--mechanism` or `--constraints` for known aspects. Use `--keywords` for distinctive technical terms. Retain required tolerances. The local index ranks bibliographic fields and original passages. A query can return up to ten papers and three excerpts per paper within 16,000 response bytes. Use `--limit` and `--evidence` for smaller responses. Repeat `--paper` to restrict the search. Omit `--require` for conceptual matches.

Read up to 20 consecutive physical pages. Page numbering starts at one. The primary text follows file order. A `supplement` can contain optical character recognition or a verified correction. Inspect the file for layout, symbols and pages with little text. Use `show ID --fields file_path` to locate it.

Omit the search query to browse. Use `--status trashed` for the recycle bin. Search matches all terms or an ordered `--phrase`. Choose `--scope all|metadata|fulltext|analysis` or require a field with `--field title|authors|doi|venue|abstract`. The year is available as an output field. Search accepts `--recent DAYS`, `--without-analysis`, `--limit`, `--offset` and either `--fields NAMES` or `--ids-only`. Continue at `next_offset`. A search hit identifies its origin through `match_source`. Use `show ID... --analyses` for the complete structured records, including shared results.

Use `findings ID` for the summary, coverage and named findings. An English question ranks up to three findings together with their immediate premises. `findings ID --finding NAME` returns a named finding, its basis and dependent findings. Local results take precedence over shared ones. Check the original before citing a conclusion.

## Structured analysis batches

1. Preview recent papers with `batch plan --limit 20`. Use `batch plan --paper ID --output FOLDER` for a specific paper or repeat `--paper` for several. Use `batch plan --limit 20 --output FOLDER` for the next batch. Explicit identifiers allow a new analysis of a current paper. Importing a revision updates the same author's local result. Choose an empty folder. It contains `plan.json` and `results/`.
2. Work on the assigned papers in that folder. Match `show ID --fields file_sha256` to the task's `pdf_sha256`. Inspect the original. Write one file at `results/ID.json` per paper.
3. Preview with `batch import FOLDER`. Resume `waiting` papers and correct individual `errors`. Review the `ready` results. Use `batch import FOLDER --apply` to save valid results when authorized. Repeating the command skips `current` papers. A plan leaves papers available for selection until import. Finish the existing folder before creating another one.

Use JavaScript Object Notation (JSON). Include `author`, `extracted_on` (YYYY-MM-DD), the assigned `pdf_sha256`, `summary`, `coverage.inspected_pages` (a list of physical page numbers) and `details` (a list of findings). Use `coverage.gaps` for unresolved issues. Keep the analysis in English and quotations in their original language.

Explain the scientific problem, the authors' central idea and how the argument supports their conclusion. For experiments, describe what changed, what remained controlled and which alternatives remain plausible. Include data, architecture and quantities where they affect interpretation. For a proof, connect assumptions to the decisive step. For reviews, distinguish the authors' synthesis from the studies they cite.

Each finding needs a `claim`, an `attribution` and an `evidence` array. Use `authors`, `author interpretation`, `cited study` (include `reference`) or `agent inference`. Each evidence entry needs a physical `page` and an exact `quote` from the primary text. Comparison collapses whitespace. Add `conditions` where needed. Give a supporting finding a unique local `detail_id` and list that name in the dependent finding's `basis` array. Explain the connection in the claim.

## Manage records

| Action | Command |
| --- | --- |
| Import files or folders | `import PATH... [--recursive]` |
| Import one file with bibliographic fields | `import FILE --metadata FILE.json` |
| Edit a record | `update ID --changes FILE.json --revision REV` |
| Retain a replacement | `replace OLD NEW --revision REV` |
| Move to the recycle bin | `trash ID... --reason "reason"` |
| Return papers to the catalog | `restore ID...` |
| Export BibTeX references | `export ID... [--output FILE.bib]` |

Import recognizes identical file content. Changed files receive a new identifier. For a version replacement, import the new file first. The retired record retains its own pages and findings. Use the old record's revision. On revision conflict, read the current record before editing.

Bibliographic fields include `title`, `authors` (a list), `year`, `doi`, `venue`, `abstract` and `version_type` (published, accepted, preprint or unknown). Import also accepts `source_urls` and `metadata_evidence`. To edit the import snapshot, supply its complete `metadata` object with identity and file paths unchanged.

## Exchange and recovery

Use `share export ID... --output FILE.papermaster` to create a version 2 bundle with original files, bibliographic records, pages and findings. Inspect a received bundle with `share import FILE`. Use `--apply` for an import without resolutions. For conflicts, pass `--resolutions FILE.json` with a mapping from bundle keys to previewed `id`, `revision` and `resolution`. Choose `keep-local`, `keep-shared` or `keep-both`. For distinct files, retain the local paper or keep both versions.

| Library task | Command |
| --- | --- |
| Inspect files, evidence and text indexes | `library doctor` |
| Check semantic coverage | `library index --status` |
| Index new or modified papers | `library index` |
| Rebuild catalog and full-text indexes as well | `library index --rebuild` |
| Inspect duplicate candidates and new record history | `library duplicates`, `library history ID` |
| Copy a consistent database and managed files | `library backup --output EMPTY_DIRECTORY` |
| Recover a backup to a separate directory | `library restore BACKUP --destination EMPTY_DIRECTORY` |
| Check desktop and skill releases | `library check-update` |

Permanent deletion requires explicit authorization. Use `library purge ID... --confirm-permanent` for selected trashed papers. Replace the identifiers with `--all` only to empty the entire recycle bin.

Commands return JSON except version, help and BibTeX output. A partial batch can return exit code 3. Inspect per-paper errors and keep successful results.
