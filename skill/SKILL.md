---
name: papermaster
description: Search and read the local PaperMaster literature database, import PDFs, and store evidence-backed analyses. Use when the user asks about their paper library, literature search, a paper identifier, reading physical pages, or saving paper analysis (文献库、论文检索、阅读论文、保存分析).
---

# PaperMaster

Use the local command-line interface. The `papermaster` command must be available on `PATH`; `references/agent-usage.md` documents the wrapper and the `PAPERMASTER_EXE` fallback.

Read `references/agent-usage.md` before the first PaperMaster operation in a session. The path is relative to this skill's directory.

Quick sequence:

1. `papermaster search "query" --scope all --limit 20`
2. `papermaster show ID` to obtain the current revision.
3. `papermaster read ID --first N --last M` to inspect physical pages.
4. `papermaster analysis ID --file analysis.json --revision REV` when the user asks to store an analysis.

Rules:

- Search first, then read physical pages.
- Explore from multiple angles and read whole papers when understanding matters; compare papers and report contradictions, assumptions, and evidence gaps.
- Distinguish original page text from stored analysis.
- Store analyses with `author`, `summary`, `sections`, `details`, and physical-page `evidence`.
- Batch operations: `import` accepts multiple PDFs or a directory; `trash` and `restore` accept multiple identifiers.
- Read the current revision with `show` before `update`, `analysis`, or `replace`.
- Trash is recoverable and requires a reason. Permanent deletion requires `--confirm-permanent` and explicit user authorization; only trashed documents can be deleted.
- Do not claim to have read pages that were not read.
- Keep task-specific relevance outside the stored analysis.

If `papermaster` is unavailable, use the executable at `PAPERMASTER_EXE`.
