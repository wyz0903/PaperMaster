# PaperMaster 1.1

PaperMaster is a personal scientific knowledge base for research agents. One local Windows library serves multiple research projects. The Simplified Chinese desktop and the command line share the same catalog, source evidence and structured findings.

## Install

Run `PaperMaster-1.1.0-win-x64-setup.exe` on 64-bit Windows. The default installation directory is `%LOCALAPPDATA%\Programs\PaperMaster`. The installer includes the desktop, command line, two offline retrieval models and the portable agent skill. A new installation creates a personal library under `%USERPROFILE%\PaperMasterLibrary`.

Version 1.1 uses database schema 4 and share bundle version 2. Create new tasks with the current application and skill. Papers with analyses in earlier formats are eligible for a new reading. Use `PAPERMASTER_LIBRARY` to select a different library before starting the application.

Open the desktop Help menu for the skill package and installation instructions. The command-line executable is `<InstallDir>\resources\papermaster-agent\papermaster-agent.exe`. PowerShell can invoke it through `& $env:PAPERMASTER_EXE`. The [command reference](docs/agent-usage.md) uses `papermaster` for the same executable.

## Work with the library

| Task | Desktop | Command line |
| --- | --- | --- |
| Acquire a paper | Drop files or press Ctrl+O | `import FILE` |
| Explore a research question | Choose the research question scope, enter an English question and press Enter | `retrieve "English question"` |
| Locate known terms | Select catalog, original text or analysis and type terms | `search "terms" --phrase` |
| Inspect evidence | Open a matching page or follow a finding to the original | `read ID --first N` |
| Prepare analysis | Select papers or choose a batch size in the analysis panel | `batch plan --output FOLDER` |
| Assess a sample | Inspect review issues in the batch preview | `batch review FOLDER ID`, then `--report` after assessment |
| Save findings | Open the task folder and confirm valid results | `batch import FOLDER`, then add `--apply` |
| Understand a paper | Read the explanation, expand supporting findings and follow evidence | `findings ID` or `findings ID "English question"` |
| Exchange papers | Choose the share bundle submenu under File | `share export`, `share import` |
| Recover the library | Use the command line for separate snapshots | `library backup`, `library restore` |

The assigned agent explains the problem, the main idea and how the method or argument works in English. Each step points to original evidence. Optional [independent review](docs/agent-usage.md#independent-review) tests whether another reader can reconstruct the reasoning. Model selection and account use remain with the agent. The library and batch folders stay separate from the installer.

[Application design](docs/application-design.md) · [Command reference](docs/agent-usage.md) · [License](LICENSE)

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e . pyinstaller
python -m venv .build\export
.\.build\export\Scripts\python.exe -m pip install torch transformers onnx onnxruntime
.\.build\export\Scripts\python.exe packaging\export_models.py
npm.cmd ci
node node_modules\electron\install.js
npm.cmd start
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests\backend.test.cjs tests\updates.test.cjs
.\build.ps1
```

The Electron main process uses a local JSON-lines connection to the same Python operations exposed to agents. The renderer uses context isolation and sandboxing. The preload interface exposes the bounded database and file operations. The application runs locally over standard input/output and local files.

`packaging/export_models.py` downloads the two pinned [retrieval models](packaging/retrieval-models.md) and writes their converted files and licenses into `.build/retrieval-models`. Run this once before packaging. A source checkout without these assets uses lexical retrieval. `packaging/backend.spec` packages the database executable and offline models. `npm run package` creates the Windows installer with the executable and skill included. `packaging/build_skill.py` builds the portable skill package. Upstream dependency licenses retain their respective terms.
