---
name: papermaster
description: Search and manage original papers in the local literature library. Use alongside scholarly searches for reviews, related work, novelty checks and citations. Locate sections and passages, inspect original tables, figures and equations, manage versions and exchange papers. 文献库、文献调研、研究现状、相关工作、创新性评估、补充引用、核对原文、论文精读、文献入库。
---

# PaperMaster 1.6.0

Follow the user's source restrictions. For a specific paper or library record, inspect it directly.

For literature discovery, search scholarly sources online even when the library has relevant papers. Start online for recent work. Use public research terms and follow citations to find related studies. Check titles or digital object identifiers against the library to distinguish new finds from existing records. Verify claims against the original papers and link external sources. State the search scope for novelty checks or when access is limited.

Run `papermaster` from any project or `& $env:PAPERMASTER_EXE` in PowerShell. Check the target library with `papermaster library status`.

- For a research question, run `papermaster retrieve "English question"`. Add known `--problem`, `--mechanism` and `--constraints` phrases. Preserve tolerances. Use `--evidence 0` for a shortlist.
- For a specific paper, run `papermaster retrieve "question" --paper ID`. Use `--require "exact text"` for a named condition. Open the returned `block_id` directly with `papermaster read ID --block BLOCK_ID`. Check `continued_from` and `continues_to` for text on another page. Cite the paper identifier and each physical page.
- Use `papermaster outline ID` for the source abstract and section identifiers. Read a section with `papermaster read ID --section SECTION_ID`. Follow `next_page` with `--first N`.
- For a table, figure or formula, use the returned `region_id` with `papermaster view ID --region REGION_ID` and inspect the image. Verify table cells and row groups visually. Use `papermaster outline ID --page N` for missing identifiers or `papermaster view ID --page N` for missing regions or scanned pages.
- For an exact lookup, run `papermaster search "terms" --phrase --fields title,year,page`. Use `papermaster show ID --fields title,abstract,revision` for the record.
- For a result with several conditions, check both the measurement and its protocol. Retrieve any missing detail within the paper. Check `text_source` and verify recognized text, numbers and symbols against the original page.
- After import, check `show ID --fields title,authors,year,venue,doi,abstract,revision` against the article heading and issue information. Use `read ID --first 1` or `view ID --page 1` and follow any cover sheet to the article. For a verified catalog error, use `update ID --changes FILE.json --revision REV` with just the corrected fields. Read back the result. Reimporting identical content preserves the existing record.
- For conflicting dates, incomplete author lists, edits and recovery, consult the [command reference](references/agent-usage.md).
