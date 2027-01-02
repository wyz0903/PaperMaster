# PaperMaster 1.10.2 command reference

Check `papermaster --version` and select the library with `--library DIRECTORY` before the command, `PAPERMASTER_LIBRARY` or the default directory `%USERPROFILE%\PaperMasterLibrary`. Back up schema 5 before opening it for writing. The desktop and `papermaster library status` upgrade it to schema 6. PowerShell can use `& $env:PAPERMASTER_EXE`. Keep leading zeros in document identifiers.

## Online search and download

Use `papermaster find "topic" --limit 5` for OpenAlex results and `papermaster find --access` for local school settings. Send a selected array to `papermaster download submit -`. Show the titles and sources and wait for explicit approval before `papermaster download confirm BATCH`. Check progress with `papermaster download status BATCH`. Use `papermaster download cancel BATCH` to stop pending work or `papermaster download resume BATCH` after restoring access. Public files run without a browser. The optional extension handles publisher sessions.

## Full-text review

Use this optional procedure to track a complete reading across batches. Use the same library throughout a session. For a selected section, use [section reading](#inspect-original-evidence).

1. `papermaster review plan 0009 0010` checks each managed source and reports page counts and text sizes in bytes. Its rough text token estimate uses 3.73 bytes per token measured on a research library with the `o200k_base` tokenizer. Language, mathematical notation and tokenizer differences can change the ratio. A missing file, incomplete page sequence or inactive document requires attention.
2. `papermaster review start 0009 0010 --question "Does the guarantee include loss of contact?"` returns the first batch and a local session identifier. Each part includes a physical page, zero-based character offsets with an exclusive end, and the unchanged stored text. A batch contains up to five pages within a 12,000-byte encoded text budget. An oversized page continues at the next character.
3. Inspect each returned part. For each required image run `papermaster review view SESSION PAGE` and open the image at `image`. Remove temporary images after inspection. Pages with recognized text or fewer than 80 non-whitespace characters in a part require rendering. Also inspect any figure, table or equation needed for the judgment. A rendered page can still be unreadable.
4. For example, if the batch has two quote pages and the following phrases actually appear on them, run `papermaster review next SESSION --ack 1 --quote "during sustained contact" --quote "excluded from the trial" --note "The trial excludes contact loss. Check whether the proof also excludes it."` Supply one phrase per entry in `quote_pages`, in order. Use at least 12 non-whitespace characters, matching case and punctuation. Whitespace is normalized. Make notes specific to each batch, including apparently conflicting evidence. For references, record leads or the absence of relevant evidence.
5. The acknowledgment returns the next batch. To resume after interruption, run `papermaster review next SESSION` without an acknowledgment. For a truncated result, save that pending response locally and inspect it in smaller slices. Never pipe unread results into acknowledgments. Read `papermaster review notes SESSION` for earlier notes and page evidence, following `next_batch` with `--first N`.
6. On `pending_check`, run `papermaster review finish SESSION`. Only `coverage=complete` confirms that all selected pages were supplied and acknowledged and the source versions still match. A changed version requires a new review. The check cannot verify comprehension or the correctness of an inference. Reopen decisive passages and cite their physical pages. Identify inaccessible supplements, unresolved figures and unreviewed papers.

The review checks the catalog revision, original file, stored page text and text source of each page. Sessions, short quotations and notes stay in the current user's local PaperMaster directory in `reviews.sqlite3`, separate from the library and share bundles. Use `papermaster review discard SESSION` to delete a review when its notes are no longer needed.

## Retrieval

| Information needed | Command |
| --- | --- |
| Relevant papers | `retrieve "English research question" --evidence 0` |
| Original evidence | `retrieve "question" --paper ID --require "exact text"` |
| Surrounding pages | `read ID --first N --last M` |
| Author abstract and section identifiers | `outline ID` |
| Paragraphs and visual regions on a page | `outline ID --page N` |
| Original section or paragraph | `read ID --section SECTION_ID`, `read ID --block BLOCK_ID` |
| Original image of a table, figure or equation | `view ID --region REGION_ID` |
| Known terms | `search "terms" --scope fulltext --phrase` |
| Current catalog | `search --recent 7 --ids-only` |
| Publication years, author and venue | `search --year-from 2020 --year-to 2025 --author Chen --venue Robotics` |
| Bibliographic fields | `show ID... --fields title,authors,year,doi,revision` |

Use the original question with `retrieve`. Add `--problem`, `--mechanism` or `--constraints` for known aspects. Use `--keywords` for distinctive technical terms. Retain required tolerances. The local index ranks bibliographic fields and original passages. A query can return up to ten papers within 16,000 response bytes. The first two papers can include up to three excerpts each. Later papers receive one shorter preview each. Repeat `--paper` to retrieve up to three excerpts for each selected paper. Use `--evidence 0` for paper discovery alone. With `--paper`, use `--require` for a case-insensitive literal condition after whitespace normalization.

Open a hit with `read ID --block BLOCK_ID` using its `block_id`. The excerpt can include nearby text. Use `section_id` for the containing section and `region_id` for a matched image when present. For example, run `retrieve "What does Table I compare?" --paper ID`, then `view ID --region REGION_ID` with the returned identifier. When one requested detail is missing, search for that detail within the paper.

Read up to 20 consecutive physical pages. Page numbering starts at one. Reading, exact search, literal conditions and passage retrieval use the same stored page. The `text_source` field identifies embedded text in file order, optical character recognition or a verified correction. An `evidence_id` such as `0719:page:6` identifies a physical page. Inspect the file for layout, symbols and pages with little text. Use `show ID --fields file_path` to locate it.

Omit the search query to browse. Use `--status trashed` for the recycle bin. Search matches all terms or an ordered `--phrase`. Choose `--scope all|metadata|fulltext` or require a field with `--field title|authors|doi|venue|abstract`. Combine inclusive year bounds, part of one author's name, part of a venue name and `--recent DAYS` with or without a query. Check `search --help` for the available filters. Use `--limit`, `--offset` and either `--fields NAMES` or `--ids-only`. Continue at `next_offset`. A search hit identifies its origin through `match_source`.

## Inspect original evidence

Use `outline ID --sections-only` to list each heading with its level, first physical page (`page`), last physical page (`end_page`) and `section_id`. The full outline includes heading levels and locations. Its `abstract` is a passage from the first three stored pages or `null` when no bounded passage is located. The bibliographic abstract in `show` is independent.

- `read ID --section SECTION_ID` includes subsections up to the next heading at the same or a higher level. For each non-null `next_page`, continue with `read ID --section SECTION_ID --first N`. If a response is truncated, repeat with a smaller page range using `--first N --last M`. If headings are missing or inaccurate, inspect the original pages and read the relevant page range.
- `outline ID --page N` lists paragraph previews and visual regions. `read ID --block BLOCK_ID` returns exact text and the containing section. Character offsets start at zero and exclude the end position. A paragraph can have several bounding boxes across columns. A missing box means the original text could not be aligned with the file, as can happen on scanned pages.
- `continued_from` and `continues_to` give the original spans of likely sentence continuations. Cite each physical page separately. The `regions` list links explicit references to matching figures, tables and equations.
- `view ID --region REGION_ID` renders the source region and its caption when located. Open the file at `image`. Formula regions can include nearby block identifiers. Table `cells` are an automatic reading of the grid. Empty cells remain empty. Inferred `row_groups` identify centered row labels using one-based row numbers. Verify spans, units, signs and numbers visually. An empty grid still includes the original image.
- `view ID --page N` renders the full page. Use `--clip LEFT TOP RIGHT BOTTOM` for a manual crop. Coordinates are unrotated page points from the upper left. The output image respects the page rotation. Supply `--output FILE.png` to create a new file or remove the temporary image after use.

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

Import preserves catalog edits when it recognizes the same file. For a different file, PaperMaster checks digital object identifiers, arXiv identifiers and previous versions linked in the recycle bin. A matching author list and a long, nearly identical abstract can also identify a renamed paper. A title alone cannot trigger automatic reuse.

When a result reports `"match":"version"`, check the retained identifier and version. A higher publication stage can still enter the library. Verify its file before replacing the old record with the old record's revision. The retired record retains its pages in the recycle bin.

### Verify and correct an import

Run `papermaster verify ID...` for online checks. PaperMaster reads the selected records directly from the library. It sends each digital object identifier to Crossref or, for arXiv identifiers, DataCite. If an identifier is missing, it searches Crossref using the title. Use it for public records only. Pass `--library DIRECTORY` to check another library.

The default report shows the public reference, missing fields, unavailable data and local conflicts. A print year takes precedence over an online year for an issue citation. Confirm an Early Access date against the copy in hand. Review title-only matches, incomplete author lists and alternative versions against the original. A title match alone cannot authorize a correction.

Use `--apply-missing` to fill empty author, year or venue fields on unedited final journal articles with a volume or issue, matching normalized title and identifier, complete registration data and no field conflicts. Each write uses the revision read before lookup. Follow the procedure below for other corrections.

1. Check each returned identifier with `show ID --fields title,authors,year,venue,doi,abstract,revision`. Check reused records before proposing a change.
2. Inspect the article heading with `read ID --first 1` or `view ID --page 1`. Follow a cover sheet to the next page. Verify the full byline in printed order, the journal or conference and its issue year. Distinguish the online publication date, issue date and preprint version date. Leave unresolved conflicts for review.
3. For a verified correction, write only changed fields to a file, for example `{"year":2025,"venue":"Journal of Measurement"}`. Run `update ID --changes FILE.json --revision REV` with the revision from step 1. On a revision conflict, read the latest record and compare the changes before retrying.
4. Repeat `show` to verify the new values and revision. Check `library history ID` for the edit. A catalog edit leaves the original file, extracted page text and import snapshot intact.

New imports use the article heading, embedded publication information, issue headings and conference details for omitted fields. Inspect `metadata.metadata_evidence` for field sources and physical pages. A dated arXiv stamp identifies the preprint version when no publication venue is found. Labeled keyword lists are stored in `metadata.keywords` and searchable in the catalog. Supplied values take precedence.

For a new PDF, omit `abstract` to let PaperMaster populate it from a labeled source span on the first three physical pages. The import snapshot records the source page and offsets under `metadata.abstract_source`. A supplied abstract takes precedence in the catalog. Check `outline ID` for the exact source text. Reading an existing paper or importing identical content preserves its catalog record.

Bibliographic fields include `title`, `authors` (a list), `year`, `doi`, `venue`, `abstract` and `version_type` (`published`, `early access`, `accepted`, `preprint` or `unknown`). Import also accepts `keywords` (a list), `source_urls` and `metadata_evidence`. Use publication links and physical page numbers for provenance. External import paths are discarded. To edit the import snapshot, supply its complete `metadata` object with the identifier and library-relative file location unchanged.

Run `library index --rebuild` to include Chinese phrases split by spaces or a line break in previously indexed pages. Rebuilding the search indexes preserves the original page text and catalog fields.

## Exchange and recovery

Use `share export ID... --output FILE.papermaster` to create a version 3 bundle with original files, bibliographic records and page text. Inspect a received bundle with `share import FILE`. Use `--apply` for an import without resolutions. For conflicts, pass `--resolutions FILE.json` with a mapping from bundle keys to previewed `id`, `revision` and `resolution`. For identical files, `keep-local` fills empty bibliographic fields and preserves existing values. For different files, `keep-local` skips the incoming document and `keep-both` creates a separate record. An omitted choice skips a duplicate.

| Library task | Command |
| --- | --- |
| Inspect files, evidence and text indexes | `library doctor` |
| Check structure and semantic coverage | `library index --status` |
| Index new or modified papers | `library index` |
| Rebuild catalog and full-text indexes as well | `library index --rebuild` |
| Inspect duplicate candidates and new record history | `library duplicates`, `library history ID` |
| Copy a consistent database and managed files | `library backup --output EMPTY_DIRECTORY` |
| Recover a backup to a separate directory | `library restore BACKUP --destination EMPTY_DIRECTORY` |
| Check desktop and skill releases | `library check-update` |

Permanent deletion requires explicit authorization. Use `library purge ID... --confirm-permanent` for selected trashed papers. Replace the identifiers with `--all` only to empty the entire recycle bin.

Commands return JSON except version, help and BibTeX output. For batch operations such as `trash` and `restore`, exit code 0 indicates success, 1 indicates complete failure and 3 indicates partial success. Inspect per-paper errors and keep successful results.
