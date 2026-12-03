# PaperMaster

A local literature database with an agent-facing command-line interface and a desktop reading interface. It imports local PDF files, extracts physical-page text, stores evidence-backed analyses from multiple authors, and supports search, citation export, library management, and portable team share bundles. The desktop interface supports search, bibliographic inspection, all stored analyses, page evidence, PDF opening, import, citation export, multi-document selection, share-bundle export, and a conflict dialog for share-bundle import; destructive management remains a command-line operation. Subject classification, tagging, project collections, and PDF annotation are outside the application.

## Documentation map

- `docs/application-design.md`: architecture, data model, interface behavior, identifier rules, and a historical report index.
- `docs/agent-usage.md`: canonical command reference for research agents.
- `skill/SKILL.md` and `skill/agents/openai.yaml`: agent skill entry point and Codex metadata.
- `AGENTS.md`: repository working rules.

The command-line interface is the single agent-facing interface. The desktop application provides a viewing-first interface for search, reading, and PDF opening; management operations remain in the command-line interface.

## Run

Open `dist/0.6.0/PaperMaster-win32-x64/PaperMaster.exe`. Keep the entire distribution folder together. It includes Electron and a packaged Python database executable; install the full folder and run the application.

## Library

The independent library defaults to `%USERPROFILE%\PaperMasterLibrary` on Windows (or `~/PaperMasterLibrary` on other systems). Supply `--library DIRECTORY` or the `PAPERMASTER_LIBRARY` environment variable to use another library. The same library is accessible from any research project.

The SQLite database is authoritative for bibliographic fields, original page text, stored analyses, and change history. Original PDF files are stored separately in `papers/` and are immutable after import. For a complete backup, close the desktop application and all agent connections, then copy the entire library directory.

The library was created by the 2026-11-02 migration and continues to receive imports and analyses. Run `papermaster stats` for current totals; dated migration measurements and decisions are in the reports listed in `docs/application-design.md`.

## Agent connection

The command-line executable is:

```text
dist/0.6.0/PaperMaster-win32-x64/resources/papermaster-agent/papermaster-agent.exe
```

Create a `papermaster` wrapper on `PATH` that invokes the shipped `papermaster-agent.exe`; `docs/agent-usage.md` documents the wrapper, the `PAPERMASTER_EXE` fallback, every command, and the share-bundle conflict resolutions. The distribution can be installed at any location. Research agents call the command-line interface directly. `export-bundle` writes one portable `.papermaster` file containing selected PDFs, bibliographic records, page text, and analyses; `import-bundle` inspects a received file before applying chosen resolutions.

`packaging/build_skill.py` bundles `skill/SKILL.md`, `skill/agents/openai.yaml`, and `docs/agent-usage.md` (as `references/agent-usage.md`) into `dist/papermaster.skill`. To install the skill for Claude Code or Codex, pass that client's skills directory with `--target`; the clients use the same commands.

```powershell
.\.venv\Scripts\python.exe packaging\build_skill.py --target "$env:USERPROFILE\.claude\skills\papermaster" --target "$env:USERPROFILE\.codex\skills\papermaster"
```

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e . pyinstaller
npm.cmd ci
node node_modules\electron\install.js
npm.cmd start
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests\backend.test.cjs
.\build.ps1
```

The Electron main process uses a local JSON-lines connection to the same Python operations exposed to agents. The renderer uses context isolation and sandboxing; the preload interface exposes the bounded database and file operations. The application runs locally over standard input/output and local files.

`packaging/backend.spec` packages the database executable. `packaging/package-electron.cjs` packages the Electron application and includes that executable. `packaging/build_skill.py` builds the portable skill package. Upstream dependency licenses retain their respective terms.
