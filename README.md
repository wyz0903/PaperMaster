# PaperMaster 1.10.2

PaperMaster is a personal scientific knowledge base for research agents. One local Windows library serves multiple research projects. The Simplified Chinese desktop and the command line use the same catalog and physical page text for reading and retrieval.

## Install

[Download PaperMaster for 64-bit Windows](https://github.com/wyz0903/PaperMaster/releases/latest) and run the installer. The installer is unsigned. The installer adds the command to your Windows user search path. Select Codex or Claude Code to install or update the skill. Restart terminals and agent clients after installation. The desktop, command line and public downloads run without a separate Python installation. The default installation directory is `%LOCALAPPDATA%\Programs\PaperMaster`. The installer includes the desktop, command line, offline retrieval and page layout models and the portable agent skill. A new installation creates a personal library under `%USERPROFILE%\PaperMasterLibrary`.

**Optional browser access.** Public full-text links work without an extension. For institutional subscriptions, close Edge, choose **School access > Microsoft Edge > Install or update browser components**, then select **Get extension from Edge Add-ons**. In [Microsoft Edge Add-ons](https://microsoftedge.microsoft.com/addons/detail/papermaster/imadcnobafkadobmeccflnndmbhcfann), select **Get** and confirm. Check the connection and save in PaperMaster. Keep only the store copy enabled if you previously loaded a local copy. See the [browser guide](browser/README.md) for sign-in and Google Chrome setup.

Uninstalling removes unchanged skill files from skill directories created by the installer. It preserves edited files, manually installed skills and your library.

Before upgrading, use the installed version to run `papermaster library backup --output DIRECTORY` to a separate empty directory.

**Upgrading from PaperMaster 1.0.0** requires a separate library. Version 1.10.2 cannot open a schema 4 library. Keep the original directory, set `PAPERMASTER_LIBRARY` to a new empty directory before launching the application and import the papers you want to keep. Importing the files creates new identifiers and leaves earlier catalog edits and history in the original library.

PaperMaster 1.10.2 uses database schema 6 and share bundle version 3. The first writable open upgrades schema 5 in one transaction and removes external import paths. Applications that require schema 5 cannot open the upgraded database. Run `papermaster library index` after a large import to complete semantic indexing.

Open the desktop Help menu for the skill package and installation instructions. The command-line executable is `<InstallDir>\resources\papermaster-agent\papermaster.exe`. PowerShell can invoke it through `& $env:PAPERMASTER_EXE`. The [command reference](docs/agent-usage.md) uses `papermaster` for the same executable.

## Work with the library

| Task | Desktop | Command line |
| --- | --- | --- |
| Acquire a paper | Drop files or press Ctrl+O | `import FILE` |
| Filter the catalog | Combine publication years, author, venue and import date | `search --year-from 2020 --year-to 2025 --author Chen --venue Robotics` |
| Correct a catalog record | Inspect the original file | `show ID --fields title,authors,year,venue,revision`, then `update ID --changes FILE.json --revision REV` |
| Explore a research question | Choose the research question scope in the search box, enter an English question and press Enter | `retrieve "English question"` |
| Locate known terms | Select catalog or original text and type terms | `search "terms" --phrase` |
| Inspect evidence | Open a matching page | `read ID --first N` |
| Track progress through complete papers | Use the [full-text review procedure](docs/agent-usage.md#full-text-review) | `review start ID... --question "Original claim"` |
| Locate the original abstract | Open the abstract and follow its source page | `outline ID` |
| List sections and page ranges | Use the command line | `outline ID --sections-only` |
| Read a section or paragraph | Use the command line | `read ID --section SECTION_ID`, `read ID --block BLOCK_ID` |
| Inspect visual evidence | Open the original file | `outline ID --page N`, `view ID --region REGION_ID` |
| Exchange papers | Choose the share bundle submenu under File | `share export`, `share import` |
| Recover the library | Use the command line for separate snapshots | `library backup`, `library restore` |

Use `papermaster find "topic"` to search OpenAlex and the [download workflow](skill/references/acquisition.md) to collect public files directly. For publisher sessions, choose an institution and a publisher in **School access** for initial sign-in. Review the titles and sources in chat and confirm the list once. The extension and host check each file, import matching papers and report each outcome. PaperMaster closes an Edge session it started when the queue is empty and the session is still unattended. Existing browser sessions stay open.

The [supported platforms](browser/README.md#supported-article-platforms) include IEEE Xplore, ScienceDirect, Springer Nature Link, Nature, Wiley Online Library, ACM Digital Library, ACS Publications, Taylor & Francis Online and SAGE Journals. The first five support institutional sign-in links. Other platforms reuse existing browser access. Only Zhejiang University of Technology has a built-in account form integration.

Use the agent skill only for academic literature tasks. General searches, software maintenance and unrelated file downloads do not require a paper search.

Prefer the final publication, followed by Early Access, the accepted manuscript and finally a preprint. To verify public bibliographic records, run `papermaster verify ID...`. The [verification guide](docs/agent-usage.md#verify-and-correct-an-import) describes the Crossref and DataCite comparisons and optional updates to empty fields.

The [acquisition guide](skill/references/acquisition.md) covers public search, subscription access and import. The agent can also use scholarly web searches directly. It favors importing verified full texts during the task and reporting inaccessible papers for the user to decide.

For new imports, PaperMaster compares the article heading and byline with embedded publication data. It extracts the title, authors, publication year, journal or conference and labeled keywords where available. Values supplied at import take precedence. Review the field sources using `show ID --fields metadata`. Importing an identical file preserves the existing record.

When a PDF is imported without a supplied abstract, PaperMaster looks for the author's labeled abstract on the first three physical pages. The reader shows the source abstract and its page when available. A differing catalog abstract remains in the bibliographic details. When the source span cannot be located, the reader uses the catalog abstract or opens the original page. Opening an existing paper leaves the catalog unchanged.

The reader opens on the first paper. Paging through the catalog keeps the current paper and reading position. Select another row to read its abstract or a matching page. Drag the divider or focus it and press the left or right arrow key to adjust the reader width. PaperMaster remembers the width. Double-click the divider to restore the default. Press Esc to close the reader.

Use multiple selection to export references or a share bundle. The application menu contains appearance, refresh, library information and agent tools.

Page numbers follow the physical file order, starting at one. Each excerpt identifies its source page and extraction method. Check figures, tables, equations and recognized text against the original document before citing them.

Run `papermaster library index --rebuild` after upgrading to refresh source block locations and include Chinese phrases split across lines in earlier imports. Retrieval can also refresh only the papers selected for excerpts. Both paths keep existing semantic vectors for unchanged papers. Check `structured` and `embedded` with `papermaster library index --status`.

Use the `block_id`, `section_id` and `region_id` returned by retrieval to open original evidence directly. A block read can include the continuation on another page. `outline` extracts the author's abstract from the first three pages and leaves the catalog abstract unchanged. `view ID --page N` renders the original page even when it has no text.

[Application design](docs/application-design.md) · [Command reference](docs/agent-usage.md) · [License](LICENSE)

## Development

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e . pyinstaller pywin32
python -m venv .build\export
.\.build\export\Scripts\python.exe -m pip install torch transformers onnx onnxruntime
.\.build\export\Scripts\python.exe packaging\export_models.py
npm.cmd ci
node node_modules\electron\install.js
npm.cmd start
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
node --test tests\access.test.cjs tests\backend.test.cjs tests\updates.test.cjs
.\build.ps1
```

The Electron main process uses a local JSON-lines connection to the same Python operations exposed to agents. The renderer uses context isolation and sandboxing. The preload interface exposes the bounded database and file operations. The application runs locally over standard input/output and local files.

`packaging/export_models.py` downloads the two pinned [retrieval models](packaging/retrieval-models.md) and writes their converted files and licenses into `.build/retrieval-models`. Run this once before packaging. A source checkout without these assets uses lexical retrieval. `packaging/backend.spec` packages the database executable and offline models. `npm run package` creates the Windows installer with the executable and skill included. `packaging/build_skill.py` builds the portable skill package. Upstream dependency licenses retain their respective terms.

### Release checks

- Review the skill instructions, command help, errors and representative responses together.
- Test the source and packaged backends, run the Electron process tests and launch the desktop with a disposable library.
- Confirm that the desktop, command line and skill package refer to the same release. Check the distribution for personal library data before sharing it.
