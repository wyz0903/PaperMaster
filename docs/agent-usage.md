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
- Search covers metadata, original page text, stored analyses, or all sources. The metadata index includes translated titles, abstract translations, and stored summaries for records without a stored analysis; the analysis index covers stored-analysis content. Terminology expansion retained in the library is reported in `expanded_terms`; `--literal` disables it.

## Read operations

```powershell
papermaster stats
papermaster search "energy tank" --scope all --limit 20 --offset 0
papermaster list --status active --limit 100 --offset 0
papermaster show 0029
papermaster show 0029 --analysis
papermaster read 0029 --first 1 --last 4
papermaster duplicates
papermaster history 0029
papermaster export 0029 0030 --output references.bib
```

`search` returns `query`, `scope`, `expanded_terms`, `results`, and `next_offset`. A full-text result includes the matching physical page and a snippet. `read` returns at most 20 consecutive pages. Check `low_text` before relying on a page with little extracted text.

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

`analysis.json` must contain a non-empty `author` and `summary`. Use `sections` and `details` for structured claims and `evidence` for physical-page support:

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
5. `papermaster show ID` to verify the new revision.
