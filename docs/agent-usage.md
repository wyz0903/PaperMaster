<!-- Canonical agent usage guide. packaging/build_skill.py bundles this file into the PaperMaster skill as references/agent-usage.md. -->
# PaperMaster agent usage

PaperMaster is a local literature database and evidence store. Research agents use its command-line interface. The application runs locally.

## Prerequisite

Install the PaperMaster command-line executable and make it available as `papermaster` on `PATH`. Create a wrapper such as `papermaster.cmd` that invokes the shipped `papermaster-agent.exe`. If `papermaster` cannot be placed on `PATH`, set `PAPERMASTER_EXE` to the full executable path and invoke that path instead.

The default library is `%USERPROFILE%\PaperMasterLibrary` on Windows and `~/PaperMasterLibrary` on other systems. Pass `--library DIRECTORY` before the subcommand, or set `PAPERMASTER_LIBRARY`, to use another library.

## Command

```powershell
papermaster --help
```

## Core concepts

- Document identifiers are four-digit strings such as `0029`.
- `revision` increases with every update, analysis, trash, restore, or replacement. Read it with `show` before a write.
- `active` documents appear in search and listing. `trashed` documents remain readable and can be restored or permanently deleted.
- Extracted pages are physical pages. `read` returns an `evidence_id` of the form `DOCUMENT:page:NUMBER`.
- Each stored analysis belongs to an author. Saving with an existing author updates that author's newest local analysis; saving with a new author adds another analysis. Shared analyses retain their original author and are not overwritten by local saves.
- Search covers metadata, original page text, stored analyses, or all sources. The metadata index includes translated titles, abstract translations, and stored summaries for records without a stored analysis; the analysis index covers all stored-analysis content. Terminology expansion retained in the library is reported in `expanded_terms`; `--literal` disables it.

## Read operations

```powershell
papermaster stats
papermaster search "energy tank" --scope all --limit 20 --offset 0
papermaster list --status active --limit 100 --offset 0
papermaster show 0029
papermaster show 0029 --analyses
papermaster read 0029 --first 1 --last 4
papermaster duplicates
papermaster history 0029
papermaster export 0029 0030 --output references.bib
```

`search` returns `query`, `scope`, `expanded_terms`, `results`, and `next_offset`. A full-text result includes the matching physical page and a snippet. `read` returns at most 20 consecutive pages. Check `low_text` before relying on a page with little extracted text. `stats` reports active and trashed document counts, page count, analyzed document count, and total stored analyses.

## Write operations

Import local PDFs:

```powershell
papermaster import "C:\Papers\selected.pdf"
papermaster import "C:\Papers\selected.pdf" --metadata metadata.json
papermaster import "C:\Papers\first.pdf" "C:\Papers\second.pdf"
papermaster import "C:\Papers" --recursive
```

Directories are scanned for PDF files; `--recursive` includes subdirectories. `--metadata` requires exactly one PDF. The result reports `sources`, `imported`, `reused`, `results`, and per-file `errors`; a single successful import also includes `id` and `created`. The optional metadata file is a JSON object. Allowed fields are `title`, `authors`, `year`, `doi`, `venue`, `abstract`, `version_type`, `source_urls`, and `metadata_evidence`. Other fields are rejected before any file is copied. The source file is preserved; the managed copy is stored in `papers/`.

Edit bibliographic fields or the metadata object:

```powershell
papermaster update 0029 --changes changes.json --revision 7
```

`changes.json` may contain `title`, `authors`, `year`, `doi`, `venue`, `abstract`, `version_type`, or `metadata`. A `metadata` edit replaces the whole object, protects `id`, `file_path`, and `source_path`, and rejects organization fields.

Store an analysis:

```powershell
papermaster analysis 0029 --file analysis.json --revision 8
```

`analysis.json` must contain a non-empty `author` and `summary`. Use a stable author name that identifies the person or agent producing the interpretation. Saving with the same author updates that author's newest local analysis and records the previous content in history; saving with a different author adds another analysis. `papermaster show ID --analyses` returns every analysis with its author, origin, timestamps, and source fingerprint. Legacy analyses may have an empty author. Use `sections` and `details` for structured claims and `evidence` for physical-page support:

```json
{
  "author": "Research agent",
  "summary": "Self-contained interpretation; state reading coverage and evidence gaps.",
  "sections": [
    {"heading": "Research question", "text": "...", "evidence": [{"page": 1, "quote": "..."}]}
  ],
  "details": [
    {"title": "Mechanism", "claim": "...", "conditions": "...", "terms": ["..."],
     "evidence": [{"page": 2, "quote": "..."}]}
  ]
}
```

`sections` and `details` are arrays of objects; both are optional. Evidence entries use physical page numbers and verbatim quotes. Stored analysis is an authored interpretation; `pages` holds the original text.

## Share bundles

Export selected documents as one portable file:

```powershell
papermaster export-bundle 0029 0030 --output "C:\Team\shared-literature.papermaster"
```

A share bundle contains the PDF, the bibliographic record, sanitized metadata, extracted page text, and all stored analyses with page evidence. Local identifiers, local file paths, note paths, analysis paths, image paths, and organization fields are removed. Scientific provenance such as source URLs, metadata evidence, Digital Object Identifier (DOI) verification, abstract translations, optical character recognition fields, and text corrections is retained.

Inspect a received bundle before importing:

```powershell
papermaster import-bundle "C:\Team\shared-literature.papermaster" --dry-run
```

The dry-run report lists new documents, same-file matches, different-file same-paper matches, possible duplicates, analysis additions, same-author analysis conflicts, bibliographic differences, bibliographic fields that will be filled, and allowed resolutions. It does not change the library.

Import without resolutions to add new documents and leave every duplicate untouched:

```powershell
papermaster import-bundle "C:\Team\shared-literature.papermaster"
```

Choose resolutions in a JSON file that maps bundle keys from the dry-run report to one of `keep-local`, `keep-shared`, or `keep-both`:

```json
{
  "<bundle-key>": "keep-both"
}
```

```powershell
papermaster import-bundle "C:\Team\shared-literature.papermaster" --resolutions resolutions.json
```

`--dry-run` and `--resolutions` are mutually exclusive. Unknown bundle keys and unknown resolution values are rejected.

| Situation | Resolution | Result |
|---|---|---|
| Same PDF | `keep-local` | Add shared analyses whose author is absent locally; keep local content for same-author conflicts; fill empty bibliographic fields. |
| Same PDF | `keep-shared` | Add missing authors; replace the newest same-author analysis with shared content and record the previous content in history; fill empty bibliographic fields. |
| Same PDF | `keep-both` | Add all non-identical shared analyses, including same-author records; keep local analyses; fill empty bibliographic fields. |
| Different PDF or possible duplicate | `keep-local` | Skip the shared document untouched. |
| Different PDF or possible duplicate | `keep-both` | Import the shared document as a separate active record with its PDF, pages, and analyses. |
| Different PDF or possible duplicate | `keep-shared` | Invalid: page evidence may not align with the local PDF. |

An incoming analysis is skipped when the same author and canonical content already exist locally. Bibliographic merging fills only empty top-level fields among `title`, `authors`, `year`, `doi`, `venue`, `abstract`, and `version_type`; non-empty local values are retained and reported as differences. The imported metadata object remains a provenance snapshot and is not deep-merged. Shared analyses are never attached to a different PDF file. Default re-import is idempotent.

## Recoverable and permanent removal

```powershell
papermaster trash 0029 --reason "Duplicate preprint; published version retained" --retain 0030
papermaster trash 0029 0031 --reason "Batch cleanup"
papermaster restore 0029 0031
papermaster replace 0029 0030 --revision 9
papermaster delete 0029 --confirm-permanent
papermaster empty-trash --confirm-permanent
```

`--retain` accepts one identifier. Batch trash and restore report per-document `results` and `errors`; single operations also include the document `id` and `status`. Trash is recoverable; page evidence remains attached to the original identifier. Permanent deletion only accepts trashed records, destroys managed files, extracted pages, stored analyses, and history, and requires explicit user authorization plus `--confirm-permanent`. Never run permanent deletion without the user's clear instruction.

## Maintenance

```powershell
papermaster reindex
```

`reindex` rebuilds the bibliographic, original-page, and stored-analysis full-text indexes. It does not change document records or revisions. Run it after manual database edits or an index change.

## Analysis content requirements

Follow the paper's own research question, methods, assumptions, experimental conditions, results, and limitations, preserving its emphasis. Do not tailor coverage or emphasis to the current task, project, conversation, or other documents in context. Keep task-specific relevance outside the stored analysis. Distinguish authors' claims, reported findings, and agent interpretations. State actual reading coverage and evidence gaps; do not imply that unread material was reviewed.

## Exploration and synthesis

- Decompose the research question into problem, method, application, and adjacent-field terms; search each angle, including Chinese and English variants and stored analyses.
- Read the original physical pages before relying on a stored analysis; read whole papers when understanding matters, not only the top-ranked snippet.
- Inspect lower-ranked and cross-domain results; compare papers and report agreements, contradictions, assumptions, and evidence gaps.
- Cite document identifiers and physical pages; distinguish authors' claims, reported findings, and your interpretation.

## Output and errors

Commands print JSON to standard output, except `export` without `--output`, which prints BibTeX. Operation errors print a JSON object with an `error` field to standard error and exit with status 1; argument errors use the standard command-line usage output. Pagination uses `next_offset`; pass it as `--offset` to continue.

## Typical agent sequence

1. `papermaster search "query" --scope all`
2. `papermaster show ID` to obtain the revision and bibliographic context.
3. `papermaster read ID --first N --last M` to inspect physical pages.
4. `papermaster analysis ID --file analysis.json --revision REV` when the user asks to store an analysis.
5. `papermaster show ID --analyses` to verify the new revision and all analyses.
6. `papermaster export-bundle IDS --output PATH` when the user asks to share selected papers.
7. `papermaster import-bundle PATH --dry-run`, present the conflicts to the user, then `papermaster import-bundle PATH --resolutions FILE` with the chosen resolutions.
