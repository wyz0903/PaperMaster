---
name: papermaster
description: Search and read the local PaperMaster literature database, import PDFs, store evidence-backed analyses, and exchange share bundles. Use when the user asks about their paper library, literature search, a paper identifier, reading physical pages, saving paper analysis, or sharing papers with colleagues (文献库、论文检索、阅读论文、保存分析、共享文献).
---

# PaperMaster

Use the local command-line interface. The `papermaster` command must be available on `PATH`; `references/agent-usage.md` documents the wrapper and the `PAPERMASTER_EXE` fallback.

Read `references/agent-usage.md` before the first PaperMaster operation in a session. The path is relative to this skill's directory.

Quick sequence:

1. `papermaster search "query" --scope all --limit 20`
2. `papermaster show ID` to obtain the current revision.
3. `papermaster read ID --first N --last M` to inspect physical pages.
4. `papermaster analysis ID --file analysis.json --revision REV` when the user asks to store an analysis.
5. `papermaster show ID --analyses` to review every stored analysis.
6. `papermaster export-bundle IDS --output PATH` or `papermaster import-bundle PATH --dry-run` when the user asks to exchange literature.

Rules:

- Search first, then read physical pages.
- Explore from multiple angles and read whole papers when understanding matters; compare papers and report contradictions, assumptions, and evidence gaps.
- Distinguish original page text from stored analysis.
- Store analyses with a stable `author` that identifies the person or agent producing them, a `summary`, `sections`, `details`, and physical-page `evidence`. Saving with the same author updates that author's newest local analysis; saving with a different author adds another analysis.
- Read the current revision with `show` before `update`, `analysis`, or `replace`; use `show ID --analyses` to review every analysis.
- Batch operations: `import` accepts multiple PDFs or a directory; `trash` and `restore` accept multiple identifiers.
- Share only documents and analyses the user selected. Use `export-bundle` to create one portable `.papermaster` file, and `import-bundle PATH --dry-run` to inspect a received file before changing the library.
- Present new documents, same-file matches, different-file matches, possible duplicates, analysis conflicts, and bibliographic differences to the user. Do not choose a merge resolution silently when local and shared content conflict.
- `keep-shared` is valid only when the bundle PDF is the same physical file as the local PDF. Never attach shared analyses to a different PDF version; import a different file as a separate record or leave it untouched.
- Preserve author attribution in shared analyses. Default re-import is idempotent because identical author and content pairs are skipped.
- Trash is recoverable and requires a reason. Permanent deletion requires `--confirm-permanent` and explicit user authorization; only trashed documents can be deleted.
- Do not claim to have read pages that were not read.
- Keep task-specific relevance outside the stored analysis.

If `papermaster` is unavailable, use the executable at `PAPERMASTER_EXE`.
