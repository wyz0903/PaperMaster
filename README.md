# PaperMaster

An Electron desktop literature database that stores agent-authored analyses with source evidence. It imports local PDF files, extracts physical-page text, and supports bibliographic editing, search, duplicate review, version replacement, BibTeX export, and recoverable or permanent deletion. It does not implement a literature reader, subject classifications, tags, or project collections.

## Documentation map

- `docs/application-design.md`: architecture, data model, interface behavior, identifier rules, and a historical report index.
- `docs/agent-usage.md`: canonical command reference for research agents.
- `skill/SKILL.md` and `skill/agents/openai.yaml`: agent skill entry point and Codex metadata.
- `AGENTS.md`: repository working rules.

The command-line interface is the single agent-facing interface. The desktop application provides database query and management screens.

## Run

Open `dist/0.5.0/PaperMaster-win32-x64/PaperMaster.exe`. Keep the entire distribution folder together. It includes Electron and a packaged Python database executable; no separate runtime installation is required.

## Library

The independent library defaults to `%USERPROFILE%\PaperMasterLibrary` on Windows (or `~/PaperMasterLibrary` on other systems). Supply `--library DIRECTORY` or the `PAPERMASTER_LIBRARY` environment variable to use another library. The same library is accessible from any research project.

The SQLite database is authoritative for bibliographic fields, original page text, stored analyses, and change history. Original PDF files are stored separately in `papers/` and are immutable after import. The database is not a disposable index: for a complete backup, close the desktop application and all agent connections, then copy the entire library directory.

The library was created by the 2026-11-02 migration and continues to receive imports and analyses. Run `papermaster stats` for current totals; dated migration measurements and decisions are in the reports listed in `docs/application-design.md`.

## Agent connection

The command-line executable is:

```text
dist/0.5.0/PaperMaster-win32-x64/resources/papermaster-agent/papermaster-agent.exe
```

The executable is named `papermaster-agent.exe`; the distribution does not include a `papermaster` wrapper. `docs/agent-usage.md` documents the required `papermaster` wrapper on `PATH`, the `PAPERMASTER_EXE` fallback, and every command. The distribution can be installed at any location. Research agents call the command-line interface directly.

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

The Electron main process uses a local JSON-lines connection to the same Python operations exposed to agents. The renderer has context isolation and sandboxing enabled, without direct Node.js or filesystem access. No web server or network port is opened.

`packaging/backend.spec` packages the database executable. `packaging/package-electron.cjs` packages the Electron application and includes that executable. `packaging/build_skill.py` builds the portable skill package. Upstream dependency licenses retain their respective terms.
