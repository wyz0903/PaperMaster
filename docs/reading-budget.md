# Full-text reading and evidence coverage

PaperMaster 1.10.0 · Local evaluation, 1 January 2027

## Decision

Choose the reading scope from the question and the user's instructions. Read selected sections in full and follow dependencies into other sections as needed. For a complete reading, supply all stored page text in order. Check original images when text is unreliable or the argument depends on visual evidence.

## How much evidence reaches the reader?

The [QASPER study by Dasigi and colleagues, page 4](https://aclanthology.org/2021.naacl-main.365.pdf#page=4) reports that evidence spans many sections of research papers. We tested the cost of selecting only a few paragraphs using the [Allen Institute for Artificial Intelligence development data, version 0.3](https://huggingface.co/datasets/allenai/qasper/blob/main/dataset_infos.json).

Of 1,005 questions on 281 papers, 800 had at least one answer with a nonempty set of text evidence that matched the supplied paragraphs after whitespace normalization. The other 205 had no such set, including questions requiring figures, unanswerable questions and alignment failures. In 160 of the 800 questions, every eligible answer required multiple paragraphs.

| Context supplied | Mean text tokens per question | At least one complete annotated evidence set | Multiple paragraphs required |
| --- | ---: | ---: | ---: |
| Abstract | 175 | 0 / 800 | 0 / 160 |
| Abstract and up to 1 matching paragraph | 289 | 127 / 800 | 0 / 160 |
| Abstract and up to 3 matching paragraphs | 527 | 298 / 800 | 10 / 160 |
| Abstract and up to 10 matching paragraphs | 1,221 | 481 / 800 | 34 / 160 |
| Abstract and up to 20 matching paragraphs | 1,784 | 560 / 800 | 56 / 160 |
| Abstract and all available paragraphs | 4,788 | 800 / 800 | 160 / 160 |

For each paper, collapse whitespace and deduplicate paragraphs in source order. Index them in a separate SQLite full-text search table using FTS5. Join the question terms returned by `papermaster.retrieval.terms` with the search operator `OR`. Rank matching paragraphs by the default BM25 relevance score and break ties by insertion order. Include the abstract once. Sum separately tokenized unique paragraphs. A question counts as covered if every evidence paragraph of at least one eligible annotation is present.

This is a keyword baseline. PaperMaster's hybrid ranking can select other passages. The full-context row is complete by construction after the alignment filter. Questions in this dataset seek information beyond the abstract. The results measure evidence availability. They cannot establish answer accuracy, novelty detection or hallucination rates.

## What does reading the local collection cost?

The read-only sample included all 1,553 active documents and 28,992 physical pages. Counts use the `o200k_base` encoding in tiktoken 0.14.0 locally. Full text joins the stored pages with one newline. Three abstract fields were empty. The table excludes prompts, model outputs, images, tool metadata and repeated conversation context.

| Text | Median tokens | 90th percentile | Collection total |
| --- | ---: | ---: | ---: |
| Catalog abstract | 248 | 331 | 391,420 |
| First physical page | 957 | 1,418 | 1,532,930 |
| All pages | 16,638 | 29,189 | 29,770,770 |
| All pages after collapsing whitespace | 15,731 | 27,418 | 28,207,747 |

Collapsing whitespace saved 5.25% in aggregate and removed layout information. The reader keeps the original text. The planning estimate uses the observed 110,918,595 encoded bytes divided by 29,770,770 tokens, rounded to 3.73 bytes per token. It is a rough estimate for similar collections. The longest document had 384,334 tokens. Of these papers, 846 exceeded 16,000 text tokens and 113 exceeded 32,000.

For illustration, screening 20 average abstracts and reading the full text of five average papers costs about 101,000 source tokens. Reading all 20 in full costs about 383,400. That saving applies only when the other 15 papers are genuinely outside the question. For a request to read all 20, schedule all 20 and preserve progress across sessions.

## Batch size

All three configurations reconstructed every stored character in order across the collection. Batches stop at five physical pages, pack whole pages where possible and split oversized pages at character boundaries. The byte limit applies to the encoded text fields. Response token measurements include field names, a fixed question and session identifier, sampling every tenth document in identifier order starting with the first, for 156 documents.

| Text budget per batch | Median batches per paper | Median response tokens | 95th percentile | Largest sampled response |
| --- | ---: | ---: | ---: | ---: |
| 6,000 bytes | 15 | 1,247 | 2,038 | 4,256 |
| 12,000 bytes | 7 | 2,640 | 3,778 | 8,310 |
| 24,000 bytes | 4 | 4,953 | 6,918 | 12,758 |

The middle setting limits large responses while avoiding many extra turns. It cannot prevent every client from truncating a response. Reopen the pending batch and inspect the remainder before acknowledging it. Batch size controls peak output. Total input cost also depends on how the client replays history and caches earlier tokens.

## Interpretation and limitations

[Liu and colleagues](https://aclanthology.org/2024.tacl-1.9/) found position-dependent failures in long-context tasks. [Li and colleagues](https://aclanthology.org/2024.emnlp-industry.66/) compared retrieval and long-context processing across several benchmarks and studied routing to reduce cost. These studies motivate screening and page-level evidence checks. They do not establish an optimal batch size for this collection.

The software checks sequence, matching quotations, required page renders and source versions. It cannot certify that an agent opened an image, understood an argument or considered every competing paper. A missing supplement, illegible formula or conflicting experiment remains a gap. A future accuracy evaluation should compare model conclusions against expert judgments on the same papers, including overstated novelty and unjustified narrowing of claims.
