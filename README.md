# PaperMaster

PaperMaster stores papers, physical pages, and authored analyses in one local library. Research agents use the command line across projects. The Simplified Chinese Electron application supports search, evidence inspection, import, citations, and sharing.

## Release 0.10.0

Published on GitHub at [wyz0903/PaperMaster](https://github.com/wyz0903/PaperMaster) under the MIT License. Unified the Master Series Cool Slate Studio visual design language with Botanical Pine accents and full **Light / Dark / Follow System** theme switching, and migrated Windows distribution to a standard local NSIS installer (`PaperMaster-0.10.0-win-x64-setup.exe`) that preserves the local literature library across upgrades and uninstalls. Research agents can query GitHub Releases on demand with `papermaster check-update` or `papermaster doctor --check-update` while keeping default library commands offline. The desktop application provides **帮助 → 检查更新…** and a silent startup update check, with direct installer download, Secure Hash Algorithm 256 (SHA-256) verification against `SHA256SUMS.txt`, and Explorer reveal.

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

- `docs/application-design.md`: architecture, data model, interface behavior, identifier rules, and a historical report index.
- `docs/agent-usage.md`: canonical command reference for research agents.
- `skill/SKILL.md` and `skill/agents/openai.yaml`: agent skill entry point and Codex metadata.
- `AGENTS.md`: repository working rules.
- [Development plan](docs/roadmap.md) lists the scope and acceptance criteria for upcoming releases.

## Run

Download and run the Windows x64 installer (`PaperMaster-0.10.0-win-x64-setup.exe`) from GitHub Releases (supports custom installation directory; defaults to per-user `%LOCALAPPDATA%\Programs\PaperMaster` and preserves your local library on upgrades). The Help menu provides the bundled agent skill, installation commands for Codex and Claude Code, and in-app update checking.

## Library

The independent library defaults to `%USERPROFILE%\PaperMasterLibrary` on Windows (or `~/PaperMasterLibrary` on other systems). Supply `--library DIRECTORY` or the `PAPERMASTER_LIBRARY` environment variable to use another library. The same library is accessible from any research project.

The SQLite database is authoritative for bibliographic fields, original page text, stored analyses, and change history. Original PDF files are stored separately in `papers/` and are immutable after import. Use the backup command for a consistent database snapshot and managed file copies.

The library was created by the 2026-11-02 migration and continues to receive imports and analyses. Run `papermaster stats` for current totals; dated migration measurements and decisions are in the reports listed in `docs/application-design.md`.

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

`packaging/backend.spec` packages the database executable. `packaging/package-electron.cjs` packages the Electron application and includes that executable. `packaging/build_skill.py` builds the portable skill package. Upstream dependency licenses retain their respective terms.
