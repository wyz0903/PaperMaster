# PaperMaster

[Download for Windows](https://github.com/wyz0903/PaperMaster/releases/latest) · [Preview and verify](https://wyz0903.github.io/en/tools/papermaster/) · [Chinese guide](https://wyz0903.github.io/tools/papermaster/) · [MIT License](LICENSE)

Search a local collection of papers and go directly to the page behind a citation. The desktop app uses Simplified Chinese. Research agents can query the same library from the command line.

[![Search results with the matching sentence highlighted on the original page](https://wyz0903.github.io/previews/papermaster/search.webp)](https://wyz0903.github.io/en/tools/papermaster/)

## Install

Run the Windows x64 installer. It defaults to `%LOCALAPPDATA%\Programs\PaperMaster` and preserves the library on upgrade. Open **帮助** for the bundled skill, installation commands for Codex and Claude Code, and update checks.

## Desktop workflow

Drop PDFs into the window or press **Ctrl+O**. Use **Ctrl+K** to search the catalog, original pages or analyses. Choose a scope before or after entering a query. **Enter** searches immediately, **↓** enters the results, **↑ / ↓** changes papers and **Space** toggles a selection.

To explore a different approach, enter a research problem and choose **找思路**, or open a paper and choose **找相关论文**. The local ranking combines distinctive terms with bilingual groups for shared mechanisms and constraints. **间接关联** isolates leads connected through an intermediate paper. Select a lead and open its intermediate paper in the detail panel, then return to the same result. Discovery samples titles, abstracts, the first two pages and up to three recent analyses. Treat these connections as starting points and verify the original pages before citing them.

A full-text result opens the matching physical page. Follow a reference from an analysis or enter a page number to inspect nearby evidence. The desktop loads analyses and complete metadata on demand. Copy a single BibTeX entry or export a selection in one file. Press **F5** to include changes made by another client.

Select **帮助 → 检查更新** to check for updates. The installer download requires a matching SHA-256 digest. Agents can run `papermaster check-update` or `papermaster doctor --check-update` while normal library operations stay offline.

The bundled skill covers research requests such as identifying prior work, checking novelty, and finding evidence for citations. The desktop installation guide includes a prompt to test automatic selection.

## Literature discovery

The current skill asks the agent to search scholarly sources online alongside the local library. The agent supplies online search. PaperMaster provides local evidence and identifies papers already in the library. Explicit source restrictions take precedence. See [skill selection checks](tests/skill-routing.md).

## Search and recovery

Find consecutive terms, restrict the query to a bibliographic field, or prefer matching physical pages. The desktop catalog and the command line use the same search options. Existing libraries retain schema 3.

```powershell
papermaster search "action chunking" --phrase --field title --rank evidence --fields title,page,evidence_id
papermaster doctor
papermaster backup --output D:\Snapshots\PaperMaster-20261213
papermaster restore-backup D:\Snapshots\PaperMaster-20261213 --destination D:\RestoredLibrary
papermaster --library D:\RestoredLibrary doctor
```

Choose new or empty directories for snapshots and restores. A snapshot contains the database and managed papers, including trash. Keep it private. Review [the search evaluation](docs/search-evaluation-0.9.0.md) for query-level results.

## Documentation map

- [Application design](docs/application-design.md) covers the data model, interface, identifiers and historical reports.
- [Command reference](docs/agent-usage.md) documents the research workflow for agents.
- [Skill entry point](skill/SKILL.md) and [Codex metadata](skill/agents/openai.yaml) configure agent access.
- [Engineering rules](AGENTS.md) describe how to work in the repository.
- [Development plan](docs/roadmap.md) lists the scope and acceptance criteria for upcoming releases.

## Library

The independent library defaults to `%USERPROFILE%\PaperMasterLibrary` on Windows (or `~/PaperMasterLibrary` on other systems). Supply `--library DIRECTORY` or the `PAPERMASTER_LIBRARY` environment variable to use another library. The same library is accessible from any research project.

The SQLite database is authoritative for bibliographic fields, original page text, stored analyses, and change history. Original PDF files are stored separately in `papers/` and are immutable after import. Use the backup command for a consistent database snapshot and managed file copies.

Run `papermaster stats` for current totals. The [design notes](docs/application-design.md) list historical migration measurements and decisions.

## Agent connection

The packaged agent executable is `<InstallDir>/resources/papermaster-agent/papermaster-agent.exe` (or `release/win-unpacked/resources/papermaster-agent/papermaster-agent.exe` in local builds). Set `PAPERMASTER_EXE` to its full path or provide a `papermaster` command on the search path. See [the command reference](docs/agent-usage.md) for use from PowerShell.

`packaging/build_skill.py` bundles `skill/SKILL.md`, `skill/agents/openai.yaml`, and `docs/agent-usage.md` (as `references/agent-usage.md`) into `dist/papermaster.skill`. Use one target per client. Update an existing installation in place. For new installations, the example below installs both clients.

```powershell
.\.venv\Scripts\python.exe packaging\build_skill.py --target "$env:USERPROFILE\.claude\skills\papermaster" --target "$env:USERPROFILE\.agents\skills\papermaster"
```

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e . pyinstaller
npm.cmd ci
node node_modules\electron\install.js
npm.cmd start
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests\backend.test.cjs tests\updates.test.cjs
.\build.ps1
```

The Electron main process uses a local JSON-lines connection to the same Python operations exposed to agents. The renderer uses context isolation and sandboxing; the preload interface exposes the bounded database and file operations. The application runs locally over standard input/output and local files.

`packaging/backend.spec` packages the database executable. `npm run package` creates the Windows installer with the executable and skill included. `packaging/build_skill.py` builds the portable skill package. Upstream dependency licenses retain their respective terms.
