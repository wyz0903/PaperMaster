# PaperMaster 1.1 application design

The primary unit is a version of a paper. The library preserves the source, locates relevant passages and stores interpretations that an agent can trace to those passages. A paper becomes searchable at import. Analysis can follow when a research task warrants it.

## Responsibilities

| User need | Owner | Main entry | State |
| --- | --- | --- | --- |
| Find relevant work | The agent formulates a question and searches scholarly sources. PaperMaster ranks local originals. | Research question scope, `retrieve` | Derived passage index |
| Locate a known record or citation | PaperMaster matches words, phrases and bibliographic fields. | Catalog, `search`, `show` | Documents and full-text indexes |
| Inspect a claim | PaperMaster supplies original text, inspected pages and attributed findings. | Details, `read`, `findings` | Physical pages, original file and structured records |
| Acquire and correct records | PaperMaster manages identity, duplicate files and versions. | Import, `update`, `replace`, `trash`, `restore` | Managed files, bibliographic fields and change history |
| Explain a contribution | The assigned agent reconstructs the idea and reasoning. PaperMaster checks sources and references. | Analysis panel, `batch plan`, `batch import` | One source-bound analysis per local author and paper |
| Evaluate an explanation | A reviewer derives questions from the original and compares another reader's answers against it. | `batch review`, batch preview | Review files in the batch folder and the scope of accepted reviews in the library |
| Exchange or recover data | The owner selects the papers or an entire library. | File menu, `export`, `share`, `library` | BibTeX citations, share bundles and backups |

The same collection serves all projects. Project relevance, search history and model account settings stay outside paper records. The desktop uses Simplified Chinese. Analyses use English with original quotations.

## Storage and retrieval

SQLite schema 4 stores document identity, bibliographic fields, source provenance, physical page text, structured analyses and new changes. A managed file is immutable. Identical bytes reuse a record. A replacement receives its own identifier. The previous record, its evidence and its analyses stay together in the recycle bin. Permanent deletion requires a separate confirmation. Bibliographic edits use the current revision.

The catalog indexes authoritative bibliographic text, related version identifiers, original pages and the content of findings. A research question uses a separate derived index over bibliographic fields and original passages. Local lexical and semantic rankings select papers. A position in a paper is a one-based physical page. Source excerpts follow file order. Stored corrections and optical character recognition are available as supplements. The original file remains available for visual inspection.

## Scientific knowledge

An agent reading an unfamiliar paper should be able to explain the authors' insight, reconstruct the method or argument and identify where the conclusions apply. Each analysis has three connected parts.

1. The summary states the problem, obstacle and central insight.
2. The explanation contains the findings in reading order. Each step answers a question specific to the paper, preserving the authors' reasoning in prose. A method may trace inputs, component interactions and output. A proof can follow a critical assumption, a construction and its consequences. An observational study can connect a measurement to competing accounts. A synthesis can explain divergent conclusions. A single paper can combine these approaches.
3. Findings carry attribution, conditions and quotations from one or more physical pages. An optional locator identifies a figure, table or equation. Direct premises form an acyclic set of references independent of reading order. Supporting measurements and comparisons remain available without interrupting the explanation.

Batch assignments and stored analyses use the same `scientific-explanation-v2` format. The command line and desktop read the explanation directly. The optional `support` array holds supplementary findings. A finding can cite a named premise in either array.

The catalog stores the format in a separate column so counts, task selection and identifier searches can skip the analysis text. Opening the library for writing initializes the column once. The catalog indexes scientific questions and claims alongside conditions, quotations and locators. A question within a paper ranks findings with their immediate premises. The returned results include any direct premises outside the ranked set. Local analyses take precedence over shared ones.

## Analysis batches

The plan records paper identifiers, titles, publication years, revisions, source fingerprints and page counts. Automatic selection prioritizes recent publication years, then recent imports. Future issue dates come last. Explicit identifiers allow a targeted reading or revision. The agent writes one file per paper. The [command reference](agent-usage.md#structured-analysis-batches) defines its contents.

| State | Meaning | Next action |
| --- | --- | --- |
| Waiting | The output file is absent. | Assign or resume this paper. |
| Ready | The source, revision, references and quotations agree. Any supplied review supports all sampled answers. | Inspect gaps and review status before import. |
| Needs attention | A record changed, validation failed or a review needs work. | Correct the result, repeat the review or prepare a fresh task. |
| Current | The library contains an explanation in the current format for this source version. | Select the paper explicitly to revisit it. |

An import commits each paper separately and updates search entries, revision and change history. The desktop limits writes to identifiers in the selected preview. Repeated imports skip completed papers. Separate plans can select the same outstanding papers until import. Resume a folder before starting another automatic selection.

## Quality assessment

Structural validation checks source identity, inspected pages, exact quotations, attribution, reading order and premise references. A caption can locate a diagram. The reviewer inspects the actual diagram to confirm its interpretation.

For [independent review](agent-usage.md#independent-review), derive questions directly from the paper. A reviewer might ask which information crosses a component boundary and why that connection matters, which premise enables the key inference, or whether a comparison isolates the proposed cause. The answer key can cite pages the extractor overlooked. A fresh reader receives the questions and the analysis without original quotations, reference answers or grades.

The reviewer judges whether each answer can be reconstructed from the analysis and agrees with the original. PaperMaster validates the cited pages, binds the review to the paper, analysis and question set, and reports incomplete, missing or contradicted reasoning with its page references. Any change to the analysis or answer key requires reassessment. The library records the reviewer and the sampled questions on successful import. The catalog excludes assessment material. Unsampled results retain their unreviewed status.

## Desktop and maintenance

The Electron renderer loads local assets with context isolation and sandboxing. A preload interface exposes bounded operations. The main process owns native dialogs and passes requests to one Python process over standard input and output. Agents call the same library operations directly through the command line.

Share bundles carry selected sources, pages and findings. A version 2 import previews duplicate files, possible version matches and conflicting authors. Source-bound findings stay attached to the matching file. A full backup copies the database and managed files into an empty directory. Recovery uses a separate directory. Derived indexes can be rebuilt from the originals.
