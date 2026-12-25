---
name: papermaster
description: Search and manage the local literature library. Use alongside scholarly searches for reviews, related work, novelty checks, and citations. Explain papers, check evidence, prepare and review analyses, manage versions and exchange papers. 文献库、文献调研、研究现状、相关工作、创新性评估、补充引用、核对原文、论文精读、文献入库、批量分析、保存分析、分析抽查。
---

# PaperMaster

Follow the user's source restrictions. For a specific paper or library record, inspect it directly.

For literature discovery, search scholarly sources online even when the library has relevant papers. Start online for recent work. Use public research terms and follow citations to find related studies. Check titles or digital object identifiers against the library to distinguish new finds from existing records. Verify claims against the original papers and link external sources. State the search scope for novelty checks or when access is limited.

Run `papermaster` from any project or `& $env:PAPERMASTER_EXE` in PowerShell. Check the target library with `papermaster library status`.

- For a research question, run `papermaster retrieve "English question"`. Add known `--problem`, `--mechanism` and `--constraints` phrases. Preserve tolerances. Use `--evidence 0` for a shortlist.
- For a specific paper, run `papermaster retrieve "question" --paper ID`. Use `--require "exact text"` for a named condition. Check `papermaster read ID --first N` and inspect figures, tables and low-text pages in the original. Cite the paper identifier and physical page.
- For an exact lookup, run `papermaster search "terms" --phrase --fields title,year,page`. Use `papermaster show ID --fields title,abstract,revision` for the record.
- Read `papermaster findings ID` for the central idea and how the method or argument works. Ask `papermaster findings ID "English question"` for specifics. Follow a premise with `--finding NAME` and verify the cited pages.
- For assigned analyses, follow the [batch workflow](references/agent-usage.md#structured-analysis-batches) and `plan.json`. Explain the insight, the steps that make it work and what the evidence establishes. Keep the English account independent of the current project.
- For an [independent review](references/agent-usage.md#independent-review), derive questions from the original before reading the analysis.
- For imports, edits, sharing and recovery, consult the [command reference](references/agent-usage.md).
