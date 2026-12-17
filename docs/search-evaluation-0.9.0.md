# PaperMaster 0.9.0 retrieval evaluation

## Run on 2026-12-13

The local collection contained 1,510 active papers and 28,339 active physical pages. Each question has one preselected target paper and one or more checked physical pages. Queries use the exact strings below. The judgments cover known papers and selected pages. Other papers and pages remain unjudged.

A paper hit means that the target appears among the first ten distinct papers. A supporting page hit requires the target's returned physical page to be in the checked set. A bibliographic match can identify a paper without providing page evidence. Each result cell reports the rank followed by the physical page when available. A dash denotes a target outside the first ten results.

## Questions and targets

| Number | Question | Search text | Paper | Checked pages |
| ---: | --- | --- | --- | --- |
| 1 | Which review discusses assembly dynamics for very large space structures? | 极大空间结构在轨组装 | 0493 | 2, 3 |
| 2 | Which review studies on-orbit assembly by spacecraft clusters? | 航天器集群 在轨组装 | 0495 | 1, 2 |
| 3 | Which study uses reinforcement learning for compliant assembly in space? | 柔顺控制 | 0492 | 1, 2 |
| 4 | Which paper reviews climbing robots for space structure construction and maintenance? | 爬行机器人 | 0497 | 1, 3 |
| 5 | Which review examines multimodal models for space robots? | 多模态大模型 | 1040 | 1 |
| 6 | Which work combines adaptive impedance control with action chunking? | action chunking | 0719 | 1 |
| 7 | Which Atari work uses discrete latent representations? | discrete world models | 0104 | 1, 2, 6 |
| 8 | Which pretraining method couples video and action diffusion? | video action diffusion | 0472 | 1, 3 |
| 9 | Which study learns passive policies using virtual energy tanks? | virtual energy tanks | 0209 | 1, 2, 3 |
| 10 | Which planner for free-floating space robots avoids inverse kinematics? | without inverse kinematics | 0114 | 1, 2 |
| 11 | Where does the 3D flow policy evaluate the effect of query points? | query points | 0327 | 3, 5 |

## Per-question results

| Number | Default | Phrase | Title | Evidence | Phrase and evidence | Latent semantic analysis |
| ---: | --- | --- | --- | --- | --- | --- |
| 1 | 1 | 1 | 1 | 1 / 2 | 1 / 2 | 1 / 30 |
| 2 | 1 | — | 1 | 1 / 1 | — | 4 / 2 |
| 3 | 1 | 1 | 1 | 1 / 9 | 1 / 9 | 7 / 3 |
| 4 | 1 | 1 | 1 | 1 / 1 | 1 / 10 | 6 / 7 |
| 5 | 1 | 1 | 1 | 1 / 2 | 1 / 1 | 9 / 4 |
| 6 | 1 | 1 | 1 | 1 / 1 | 1 / 1 | — |
| 7 | 2 | 2 | 1 | 2 / 9 | 1 / 14 | — |
| 8 | 2 | 5 / 6 | 1 | 2 / 1 | 4 / 6 | — |
| 9 | 1 | 1 | 1 | 1 / 1 | 1 / 1 | — |
| 10 | 1 | 1 | 1 | 1 / 1 | 1 / 1 | — |
| 11 | 2 | 1 | — | 2 / 3 | 2 / 3 | — |

## Cost and coverage

| Mode | Target papers out of 11 | Checked pages out of 11 | Median query time in milliseconds | Median result bytes |
| --- | ---: | ---: | ---: | ---: |
| Default | 11 | 0 | 23.0 | 518 |
| Phrase | 10 | 0 | 6.5 | 507 |
| Title | 10 | 0 | 7.7 | 54 |
| Evidence | 11 | 8 | 21.3 | 502 |
| Phrase and evidence | 10 | 6 | 7.5 | 502 |
| Latent semantic analysis | 5 | 1 | 4.6 | 504 |

The five lexical modes used the existing SQLite indexes, three passes over the question set, and `--limit 10 --fields page,score`. Timing covers the in-process query. Response size measures the compact result array in bytes, including identifiers and excluding the outer response. The title restriction frequently returned fewer than ten results. Rebuilding the existing indexes in a restored copy took 99.4 seconds for 1,522 records, 28,584 pages, and 889 analyses, including trash. The release adds no persistent search index.

The offline semantic comparison used one pass over the same questions. It weighted normalized page terms by term frequency and inverse document frequency, used sublinear term frequencies, a minimum of three pages per term, and a 24,000-term vocabulary. Truncated singular value decomposition used 96 components, five iterations, and random seed 42. Cosine similarity ranked pages, retaining the first page per paper. Fitting and projecting the page corpus took 7.2 seconds. The page vectors and projection matrix occupied 20,098,176 bytes, excluding vocabulary and training memory. The model was evaluated in memory using scikit-learn 1.9.0.

## Release decision

Keep the existing default. Evidence ranking preserves the order of bibliographic hits and chooses a matching physical page where available. An earlier version placed every page match ahead of all bibliographic hits. It found nine targets and seven checked pages, missing questions 6 and 7. The released version recovered both papers. Its pages for questions 3, 5, and 7 remain outside the checked set.

Phrase matching missed question 2. Title filtering missed question 11 because the query names an experimental detail. Both modes remain explicit. The evaluated semantic model missed six targets, including all English queries, so it remains an offline experiment. These judgments informed the ranking design and are a regression set. A separate question set would be needed to estimate performance on new topics.
