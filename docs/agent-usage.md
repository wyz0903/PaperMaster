# PaperMaster 1.1 command reference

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
| Scientific explanation | `findings ID` |
| Specific findings | `findings ID "English question"` |

Use the original question with `retrieve`. Add `--problem`, `--mechanism` or `--constraints` for known aspects. Use `--keywords` for distinctive technical terms. Retain required tolerances. The local index ranks bibliographic fields and original passages. A query can return up to ten papers and three excerpts per paper within 16,000 response bytes. Use `--limit` and `--evidence` for smaller responses. Repeat `--paper` to restrict the search. Omit `--require` for conceptual matches.

Read up to 20 consecutive physical pages. Page numbering starts at one. The primary text follows file order. A `supplement` can contain optical character recognition or a verified correction. Inspect the file for layout, symbols and pages with little text. Use `show ID --fields file_path` to locate it.

Omit the search query to browse. Use `--status trashed` for the recycle bin. Search matches all terms or an ordered `--phrase`. Choose `--scope all|metadata|fulltext|analysis` or require a field with `--field title|authors|doi|venue|abstract`. The year is available as an output field. Search accepts `--recent DAYS`, `--without-analysis`, `--limit`, `--offset` and either `--fields NAMES` or `--ids-only`. Continue at `next_offset`. A search hit identifies its origin through `match_source`. Use `show ID... --analyses` for the complete structured records, including shared results.

Read `findings ID` for the idea, ordered explanation, page references and gaps. An empty `explanation` means only individual findings were recorded. An English question ranks up to three findings with their immediate premises. Use `findings ID --finding NAME` for original quotations, direct premises and dependent findings. Local results take precedence over shared ones. Check the original before citing a conclusion.

## Structured analysis batches

1. Use `batch plan --limit 20 --output FOLDER` for recent unanalysed papers. For selected papers use `batch plan --paper ID --output FOLDER` and repeat `--paper` as needed. Omit `--output` to preview. Choose an empty folder for a new plan. Resume existing tasks in their original folder.
2. Read `plan.json`. Match `show ID --fields file_sha256` to the assigned `pdf_sha256`. Inspect the full argument, including figures and equations. Write one English result to `results/ID.json` per paper. Preserve leading zeros and the original language of quotations.
3. Run `batch import FOLDER` to preview. Check `gaps`, `unreviewed`, `reviews` and `errors`. Complete `waiting` papers and revise individual results. When authorized, `batch import FOLDER --apply` saves the ready papers and skips completed tasks. Reanalysing a selected paper updates the same author's local result.

### Explain the contribution

Start with the obstacle and the insight that changes how the problem can be approached. Select and combine the questions that matter for this paper.

- How does a representative input reach the output? Trace the architecture, what each component consumes and produces, how the parts interact and why the design addresses the obstacle. Explain differences between learning and use when relevant.
- Which assumption enables the decisive inference? What does the argument establish, and where would it fail?
- How was the phenomenon observed? Which comparison distinguishes competing explanations? What remains confounded?
- How does the synthesis reconcile or explain divergent studies? Which claims come from the cited studies?
- How does a resource's construction shape the conclusions one can draw with it?

Use the decisive test, observation, proof or counterexample to establish the scope of the explanation. Preserve measurements, conditions and uncertainties that change the conclusion. Attribute proposed rationales and independent inferences explicitly.

### Write the result

Use JavaScript Object Notation (JSON) with `author`, `extracted_on` (YYYY-MM-DD), `pdf_sha256`, `summary`, `explanation`, `details` and `coverage`.

| Field | Content |
| --- | --- |
| `summary` | The problem, obstacle and central insight in connected prose. |
| `explanation` | An ordered array of unique `detail_id` strings. Each referenced finding asks a paper-specific `question` and answers it in the `claim`. Read them in sequence to check that the reasoning is complete. |
| `details` | All findings, including supporting observations. Each has a `claim`, `attribution` and `evidence` array. Give referenced findings a unique string `detail_id`. |
| `coverage` | List inspected physical page numbers in `inspected_pages` and unresolved questions as strings in `gaps`. |

Use `authors`, `author interpretation`, `cited study` (include `reference`) or `agent inference` for attribution. Add `conditions` when needed. Use `basis` to identify the direct supporting findings by their local identifiers. Explain their relevance in the claim. The sequence in `explanation` sets reading order. A supporting finding can appear anywhere in `details`.

Each evidence entry contains a physical `page` and an exact `quote` from that page. Comparison collapses whitespace. Cite all pages needed for a connection. Add a `locator` such as `Figure 2` or `Equation 4` alongside a caption or accompanying text. Verify visual details in the file.

## Independent review

Review a sample when assessing the quality of an extraction. Use a fresh reader and a reviewer familiar with the original.

1. Before opening the analysis, write `reviews/ID.json` with `pdf_sha256` and a `questions` array. Give each entry a `question`, an `expected` answer and original `evidence` entries. Ask what connects the decisive steps, why the idea works and what limits its use. The reviewer can cite pages the extractor missed.
2. Give the reader only the output of `batch review FOLDER ID`. It uses the candidate result, or the stored analysis for a selected paper without a candidate. Have the reader reconstruct the reasoning from the explanation and consult supporting findings for evidence. Ask them to identify anything the material leaves open.
3. Compare the answers with both the analysis and the paper. Add the returned `review_id` and the `reviewer` name to the review file. For each question record the reader's `answer`, a `verdict` and a `reason` identifying the relevant step or omission. Choose `supported` for a grounded answer, `partial` for incomplete reasoning, `missing` for absent information and `contradicted` for a conflict with the paper.
4. Run `batch review FOLDER ID --report`. Correct flagged explanations and repeat the review after changes. Reviewed candidates require support for every sampled answer before import. Papers without a review file remain eligible as `unreviewed`. A saved `assessment` identifies the reviewer and sampled questions. Detailed answers and judgments stay in the task folder.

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
