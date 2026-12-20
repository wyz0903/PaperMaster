---
name: papermaster
description: Search and manage the local literature library. Use alongside scholarly searches for reviews, related work, novelty checks, and citations. Verify paper text, save analyses, manage versions, and share papers. 文献库、文献调研、研究现状、相关工作、创新性评估、补充引用、核对原文、论文精读、文献入库、保存分析。
---

# PaperMaster

Follow the user's source restrictions. For a specific paper or library record, inspect it directly.

For literature discovery, search scholarly sources online even when the library has relevant papers. Start online for recent work. Use public research terms and follow citations to find related studies. Check titles or digital object identifiers against the library to distinguish new finds from existing records. Verify claims against the original papers and link external sources. State the search scope for novelty checks or when access is limited.

Run `papermaster` from any project or `& $env:PAPERMASTER_EXE` in PowerShell.

- Find papers with `papermaster search "query" --fields title,year,match_source,page --limit 10`. Continue with `--offset` using `next_offset`.
- For inspiration across fields, run `papermaster discover "constraint or mechanism" --limit 12` and `papermaster discover --seed ID` on a relevant paper. Inspect a different object or method, follow any `via` record, and verify the original pages. Explain the transferable idea and where the analogy breaks. A connection alone is not evidence.
- Use `--rank evidence` to locate matching physical pages, `--phrase` for consecutive terms, or `--field title` to restrict the search.
- List recent papers awaiting analysis with `papermaster list --recent 7 --without-analysis --ids-only`.
- Check evidence with `papermaster read ID --first N --last M`. For local evidence, cite the document identifier and physical page. Attribute stored interpretations to their authors.
- Read selected fields with `papermaster show ID... --fields title,abstract,revision`. Add `--analyses` when reviewing interpretations.
- Check for newer PaperMaster desktop builds or skill packages on demand with `papermaster check-update`.
- For requested writes, sharing, and maintenance, consult [the command reference](references/agent-usage.md). Use the current record revision for edits.

Base a saved analysis on the paper's objectives, methods, conditions, results, and limitations. Link claims to inspected pages. Keep relevance to the current task in the conversation.
