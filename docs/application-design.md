# PaperMaster 1.0 application design

The primary unit is a version of a paper. The library preserves the source, locates relevant passages and stores interpretations that an agent can trace to those passages. A paper becomes searchable at import. Analysis can follow when a research task warrants it.

## Responsibilities

| User need | Owner | Main entry | State |
| --- | --- | --- | --- |
| Find relevant work | The agent formulates a question and searches scholarly sources. PaperMaster ranks local originals. | Research question scope, `retrieve` | Derived passage index |
| Locate a known record or citation | PaperMaster matches words, phrases and bibliographic fields. | Catalog, `search`, `show` | Documents and full-text indexes |
| Inspect a claim | PaperMaster supplies original text, inspected pages and attributed findings. | Details, `read`, `findings` | Physical pages, original file and structured records |
| Acquire and correct records | PaperMaster manages identity, duplicate files and versions. | Import, `update`, `replace`, `trash`, `restore` | Managed files, bibliographic fields and change history |
| Produce knowledge | PaperMaster prepares assignments and checks results. The chosen agent reads and interprets each paper. | Analysis panel, `batch plan`, `batch import` | A local batch folder and one transaction per saved result |
| Exchange or recover data | The owner selects the papers or an entire library. | File menu, `export`, `share`, `library` | BibTeX citations, share bundles and backups |

The same collection serves all projects. Research questions, relevance to a current task and model account settings stay outside paper records. The desktop uses Simplified Chinese. Analyses use English with original quotations.

## Storage and retrieval

SQLite schema 4 stores document identity, bibliographic fields, source provenance, physical page text, structured analyses and new changes. A managed file is immutable. Identical bytes reuse a record. A replacement receives its own identifier. The previous record, its evidence and its analyses stay together in the recycle bin. Permanent deletion requires a separate confirmation. Bibliographic edits use the current revision.

The catalog indexes authoritative bibliographic text, related version identifiers, original pages and the content of findings. A research question uses a separate derived index over bibliographic fields and original passages. Local lexical and semantic rankings select papers. A position in a paper is a one-based physical page. Source excerpts follow file order. Stored corrections and optical character recognition are available as supplements. The original file remains available for visual inspection.

A structured analysis identifies the author, date, source fingerprint and inspected pages. Each finding contains a claim, attribution and evidence. A named finding may support another through a local, acyclic reference. A question about a paper ranks findings using the text of their immediate premises. The detail view also displays dependent findings. Local analyses take precedence over shared ones.

## Analysis batches

The plan records paper identifiers, titles, publication years, revisions, source fingerprints and page counts. Automatic selection prioritizes recent publication years, then recent imports. Future issue dates come last. Explicit identifiers allow a targeted reading or revision. The agent writes one file per paper. The [command reference](agent-usage.md#structured-analysis-batches) defines its contents.

| State | Meaning | Next action |
| --- | --- | --- |
| Waiting | The output file is absent. | Assign or resume this paper. |
| Ready | The result, source, revision and quoted passages agree. | Inspect and confirm import. |
| Needs attention | A record changed or a result failed a source or structure check. | Correct the result or prepare a fresh task. |
| Current | The library contains structured findings for this version. | Skip automatic assignment. Use explicit selection for a new reading. |

An import commits each paper separately and updates search entries, revision and change history. The desktop limits writes to identifiers in the selected preview. Repeated imports skip completed papers. Separate plans can select the same outstanding papers until import. Resume a folder before starting another automatic selection.

## Desktop and maintenance

The Electron renderer loads local assets with context isolation and sandboxing. A preload interface exposes bounded operations. The main process owns native dialogs and passes requests to one Python process over standard input and output. Agents call the same library operations directly through the command line.

Share bundles carry selected sources, pages and findings. A version 2 import previews duplicate files, possible version matches and conflicting authors. Source-bound findings stay attached to the matching file. A full backup copies the database and managed files into an empty directory. Recovery uses a separate directory. Derived indexes can be rebuilt from the originals.
