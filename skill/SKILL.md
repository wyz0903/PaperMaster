---
name: papermaster
description: Use only for academic tasks that require scholarly papers or management of a research literature library. Find, read, download or import academic papers, review related studies, check research novelty and verify scholarly citations.
---

# PaperMaster 1.10.0

First check whether the user's goal requires academic literature. Skip PaperMaster and paper searches for unrelated tasks, including software development, troubleshooting, releases, general web searches and ordinary file downloads. Mentions of research, references, a library or the PaperMaster project alone do not trigger a search. In mixed requests, use this skill only for the academic literature portion.

Follow the user's source restrictions. For a specific paper or library record, inspect it directly.

For literature discovery, search scholarly sources online even when the library has relevant papers. Start online for recent work. Use public research terms and follow citations to find related studies. Check titles or digital object identifiers against the library to distinguish new finds from existing records. Verify claims against the original papers and link external sources. State the search scope for novelty checks or when access is limited.

Run `papermaster` from any project or `& $env:PAPERMASTER_EXE` in PowerShell. Check the target library with `papermaster library status`.

## Choose what to read

Follow the user's requested scope. Otherwise, decide which passages, sections or entire papers answer the question. Expand the scope when the evidence depends on other parts of the paper.

Use `papermaster outline ID --sections-only` to list headings and page ranges. Read each selected section in full with `papermaster read ID --section SECTION_ID`. If `next_page` is present and non-null, repeat the same command with `--first N` using that page number. Inspect relevant figures, tables and equations in the original.

For a complete paper, the [full-text review tools](references/agent-usage.md#full-text-review) can track progress across batches.

## Find and collect papers

For a download request, run `papermaster download submit selected.json` to prepare one draft. Show its count, titles and sources in this chat. Ask once for approval to download and import that list. Wait for the user's explicit reply.

Only after approval, run `papermaster download confirm BATCH` with the exact `batch` value returned for the reviewed draft. Independent files transfer in the background without a browser. Only publisher sessions require the optional extension. On refusal or changes, use `papermaster download cancel BATCH`. Prepare a new draft for any revised list and let the user review it. Check `papermaster download status BATCH` while the state is `public`, `queued`, `running` or `resuming`. On `paused`, stop polling and report the completed papers, `instruction` and `recovery`. Resume the same approved list after access returns. Cancel pending work if the user asks to stop. Verify the per-paper results and managed records. See the [full-text acquisition guide](references/acquisition.md).

Use background transfers only. Leave the user's tabs, keyboard and clipboard untouched. Use the configured browser session for the [supported publishers](references/acquisition.md#confirm-one-list-in-chat). The desktop School access settings control institutional sign-in. Leave verification challenges to the user. Follow the [recovery steps](references/acquisition.md#resume-after-sign-in) for interrupted downloads. Use authorized sources and keep credentials out of messages, arguments and files.

Prefer the final publication, followed by Early Access, the accepted manuscript and finally a preprint. If a preferred version is unavailable, import the best accessible copy and report the version obtained. Preserve earlier copies when adding a final publication.

Prefer importing verified full texts during the task, including papers downloaded for a review. Use `papermaster import FILE...` and check the returned identifiers. Work from the managed copies so project folders stay clear. Honor requests for links only, no downloads or no library changes.

For online bibliographic checks, run `papermaster verify ID...`. This compares selected records with public registration data. Review [identity, version and field differences](references/agent-usage.md#verify-and-correct-an-import) before applying changes.

Account for new and reused papers in the result. For missing full texts, give the publication link, the access obstacle and the choices available to the user. Leave the next step to them.

## Inspect the local library

- Screen with `papermaster retrieve "English question" --evidence 0`. Add known `--problem`, `--mechanism` and `--constraints` phrases. Preserve tolerances.
- To recheck a passage, run `papermaster retrieve "question" --paper ID`. Use `--require "exact text"` for a named condition. Open the returned `block_id` directly with `papermaster read ID --block BLOCK_ID`. Check `continued_from` and `continues_to` for text on another page. Cite the paper identifier and each physical page.
- For a table, figure or formula, use the returned `region_id` with `papermaster view ID --region REGION_ID` and inspect the image. Verify table cells and row groups visually. Use `papermaster outline ID --page N` for missing identifiers or `papermaster view ID --page N` for missing regions or scanned pages.
- For an exact lookup, run `papermaster search "terms" --phrase --fields title,year,page`. Use `papermaster show ID --fields title,abstract,revision` for the record.
- For a result with several conditions, check both the measurement and its protocol. Retrieve any missing detail within the paper. Check `text_source` and verify recognized text, numbers and symbols against the original page.
- After import, check `show ID --fields title,authors,year,venue,doi,abstract,revision` against the article heading and issue information. Use `read ID --first 1` or `view ID --page 1` and follow any cover sheet to the article. For a verified catalog error, use `update ID --changes FILE.json --revision REV` with just the corrected fields. Read back the result. Reimporting identical content preserves the existing record.
- Use only the authors' abstract from the same version of the work. Check the full text and the publisher or repository record. Leave the abstract empty when the authors supplied none.
- Use revision history for routine catalog corrections. Before creating a database backup, check whether an existing restore point covers the task. After verifying the changes and the retained restore point, recycle only task backups confirmed to be redundant. Preserve user-created backups, active databases, indexes and managed papers.
- For conflicting dates, incomplete author lists, edits and recovery, consult the [command reference](references/agent-usage.md).
