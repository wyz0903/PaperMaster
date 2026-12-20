# PaperMaster command reference

Use `papermaster --version` to identify the executable and `papermaster stats` to check the library directory and counts. PowerShell can invoke the installed executable with `& $env:PAPERMASTER_EXE stats`. Use `papermaster --library DIRECTORY COMMAND` to select a library for one invocation. The default is `PAPERMASTER_LIBRARY` or `%USERPROFILE%\PaperMasterLibrary`.

## Retrieval

Keep leading zeros in document identifiers. Start with the fields needed for the question.

| Command | Result |
| --- | --- |
| `list [--status active\|trashed]` | Bibliographic records and revisions |
| `search "query" [--scope all\|metadata\|fulltext\|analysis] [--literal]` | Ranked active records. The literal option disables terminology expansion. |
| `discover [question] [--seed ID] [--limit 20]` | Up to 100 exploratory leads with source text and the terms behind each connection |
| `show ID... [--fields NAMES] [--analyses]` | One record or a batch in request order. Add analyses when reviewing stored interpretations. |
| `read ID --first N [--last M]` | One to twenty consecutive physical pages, numbered from one |
| `history ID` | Recorded changes and prior values |
| `export ID... [--output FILE]` | BibTeX citations |

`list`, `search`, and `show` accept comma-separated fields such as `--fields title,year,revision`. Each record includes `id`. Search also offers `match_source`, `page`, `evidence_id`, `score`, `analysis_id`, `analysis_author`, and `snippet`. Use command help for the full field list.

For cross-domain discovery, describe a constraint. Try `discover "delayed feedback"`, then `discover --seed 0001`. A query and a seed can be combined. The comparison uses titles, abstracts, the first two physical pages and the latest three analyses, with bounded excerpts. It weights uncommon terms and bilingual concept groups, follows selected intermediate records (`via`) and discounts repeated leads. The seed is excluded. The result count covers the returned leads only. Inspect the source and the intermediate paper before drawing conclusions. Use full-text search for occurrences outside this sample.

For `list` and `search`, combine these options as needed.

- `--ids-only` returns identifier strings in `results`. Use it instead of `--fields` for selection. A search can return up to 2,000 identifiers or 200 records per request.
- `--recent 7` selects the last seven days by import time. Lists show newest first. Searches retain relevance order.
- `--without-analysis` selects records with zero stored analyses.
- `--limit N --offset N` selects a page. The filtered count is `total`. Continue with `next_offset` until null.

A batch such as `show 0001 0002 --fields title,abstract,revision` returns `results` and `errors`. Missing identifiers appear in `errors`.

Use `--phrase` for consecutive normalized terms in query order. Use `--field title`, `authors`, `doi`, `venue`, or `abstract` to require a match within that field. Both options disable terminology expansion. A field restricts eligible papers. The scope selects which sources to search within them.

`search "action chunking" --rank evidence --fields title,match_source,page,evidence_id` prefers matching pages within a paper. Physical-page matches provide an evidence identifier. Use `--scope fulltext` when every result needs a page.

Use excerpts to locate evidence. Read the relevant pages, including experimental conditions and qualifications. For broader synthesis, compare methods, assumptions, and results across the papers. Report the scope of the evidence examined. Check figures or tables in the original Portable Document Format (PDF) file when extraction omits details.

## Saving an analysis

Use `analysis ID --file FILE --revision REV` when the user requests a stored analysis. Use the current revision from a result or `show ID --fields revision`. On `revision_conflict`, review the new record before revising the edit.

The input is a JavaScript Object Notation (JSON) object. Required fields are a stable `author` and a self-contained `summary`. A save updates the author's latest local analysis or creates one. Shared analyses retain their attribution.

Describe the paper in proportion to its own objectives, methods, experiments, results, and limitations. Distinguish reported findings from interpretation. Include numerical conditions, comparisons, units, and uncertainty where relevant. Write direct claims and identify the evidence for each. Reserve project relevance and comparisons introduced by the current conversation for the reply.

- `sections` is an array of objects with `heading`, `text`, and `evidence`.
- `details` is an array of individual findings with `claim`, `conditions`, and `evidence`.
- Each `evidence` entry gives a physical `page` and a short exact `quote`. Use the returned `evidence_id` if recording a page reference.
- Use `coverage` to record pages examined and specific gaps in the available evidence.

## Import and editing

`import PATH... [--recursive] [--metadata FILE]` accepts PDFs and directories. A single PDF can take a JSON object with `title`, `authors` (array), `year` (integer), `doi` (Digital Object Identifier), `venue`, `abstract`, `version_type`, `source_urls` (array), and `metadata_evidence`. Version values are `published`, `accepted`, `preprint`, and `unknown`.

Identical bytes reuse the existing identifier. A reused record with `status: trashed` can be restored. Changed content at the same acquisition path gets a new identifier and returns `previous_id`. Review `duplicates` for related titles and publication identifiers. Use `replace OLD NEW --revision REV` with the old record's revision to retain the new version and move the old record, pages, and analyses to trash.

`update ID --changes FILE --revision REV` accepts changed bibliographic fields, `version_type`, and `metadata`. To edit the import snapshot, copy the complete `metadata` object from `show`, preserve `id`, `source_path`, and `file_path`, then submit the revised object under `metadata`. Edit top-level fields separately to change the catalog.

## Sharing

`export-bundle ID... --output FILE.papermaster` includes each selected PDF, record, page text, and all analyses. Confirm the selection and intended recipient before sending a bundle.

Inspect with `import-bundle FILE --dry-run`. Review matches, author conflicts, and bibliographic differences. Apply agreed choices with `import-bundle FILE --resolutions CHOICES.json`. A plain import adds new records and skips matches.

For each decision, use the preview's `key` as the JSON property name. Copy `existing.id` and `existing.revision` into its value alongside `resolution`. On conflict, inspect again and review the changes.

| Choice | Same PDF | Different PDF |
| --- | --- | --- |
| Omit key | Skip | Skip |
| `keep-local` | Keep local conflicts | Skip |
| `keep-shared` | Replace conflicting analysis by the same author | Unavailable |
| `keep-both` | Retain both analyses | Create a separate record |

Same-file merges add new authors and fill empty fields. Identical analyses are skipped.

## Maintenance

- `trash ID... --reason TEXT [--retain ID]` and `restore ID...` change trash status.
- With explicit permission for permanent deletion, use `delete ID... --confirm-permanent` for selected trashed records or `empty-trash --confirm-permanent` for the entire trash.
- `doctor [--check-update]` checks the library in read-only mode, including trash. Exit code 1 indicates findings or a failed check. Inspect `counts` and `issues` before choosing a repair. Add `--check-update` to also query GitHub Releases without failing offline library checks.
- `check-update [--timeout SECONDS] [--repo OWNER/NAME]` queries GitHub Releases (default `wyz0903/PaperMaster`, 8-second timeout) and returns `current_version`, `latest_version`, `update_available`, `release_url`, `published_at`, `notes`, and release `assets`. Use it on demand or when troubleshooting to inform the user when a newer desktop distribution or `papermaster.skill` package is available.
- `backup --output DIRECTORY` creates a snapshot containing the database and all managed papers. Use a new or empty directory outside the library.
- `restore-backup SNAPSHOT --destination DIRECTORY` restores to a separate new or empty directory. Verify it with `papermaster --library DIRECTORY doctor`.
- `verify-sources` fills missing source fingerprints when extracted pages match the stored text. Review `errors` for unresolved records.
- `reindex` rebuilds search indexes.

Commands return JSON except for help, version, and direct BibTeX output. Exit codes are 0 for success, 1 for failure, 2 for usage errors, and 3 for partial completion. Read batch results before retrying failed items.
