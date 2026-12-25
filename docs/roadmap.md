# Development plan

## Release 0.6.1 baseline

The 2026-12-13 comparison used a local library with 1,510 active records. For the all-source query `control` with offset 500 and limit 20, three in-process searches had median durations of 1,621 milliseconds before the change and 284 milliseconds after it. The comparison included every returned field. The other checks covered a Chinese query and separate metadata, full-text, and analysis scopes. These measurements describe one library and machine.

## Release 0.7.0 — Selective retrieval

The release adds field selection, identifier lists, ordered batch reads, import-time filtering, and filtering by analysis availability. Desktop and command-line searches use the same filters. The desktop connection reads and writes Unicode using the 8-bit Unicode Transformation Format (UTF-8).

### Local measurements on 2026-12-13

The library contained 1,510 active records. The median of five packaged `--version` invocations was 131.1 milliseconds. Query times below are medians of five in-process searches, excluding process startup and serialization. Byte counts measure the packaged command's standard output for 20 results. Selected fields were `title,year,match_source,page` plus the document identifier.

| Query | Offset | Default milliseconds | Selected milliseconds | Identifiers milliseconds | Default bytes | Selected bytes | Identifiers bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| control | 0 | 209.0 | 216.2 | 230.5 | 19,521 | 3,254 | 237 |
| control | 500 | 236.9 | 179.0 | 160.7 | 21,100 | 3,263 | 238 |
| 机器人 | 0 | 61.0 | 44.7 | 52.0 | 34,228 | 2,928 | 238 |
| 机器人 | 500 | 99.1 | 40.5 | 41.7 | 33,678 | 3,237 | 239 |

Fetching ten records with `show` returned 285,588 bytes by default and 1,131 bytes with `--fields title,year,revision`. The main benefit across queries was smaller responses. The first English page took longer with projection in this run.

The comparison with 0.6.1 checked 4,779 results across two all-source queries and three English source-specific queries. Ordering, scores, excerpts, and evidence locations matched. The new total agreed with every concatenated page sequence. In a disposable library, 125 desktop connection queries remained consistent during five separate command-line writes. The catalog test selected 202 filtered records across pages and passed all 205 active identifiers to the full export handler.

## 0.8.0 scope delivered in 0.9.0 — Library integrity and recovery

The read-only diagnostic checks managed files, analysis source fingerprints, physical pages, quotations, and the three search indexes. Explicit repair commands cover missing fingerprints and index reconstruction. A migration fixture exercises historical analysis objects. Failed index rebuilds preserve the prior state and report the document identifier.

On 2026-12-13, a complete local backup took 25.83 seconds. Restoration to an empty directory took 37.11 seconds. A row-by-row comparison matched all 1,522 records, 28,584 pages, 889 analyses, three settings, and 3,856 history entries. The restored library passed the full diagnostic in 60.62 seconds. The test used temporary directories.

## Release 0.9.0 — Search quality

The desktop and command-line interfaces support normalized phrases, bibliographic field constraints, and evidence ranking. The [retrieval evaluation](search-evaluation-0.9.0.md) records the Chinese and English queries, target papers, physical pages, ranking comparisons, timings, and index costs. The default search retained identical results for the 4,779 entries compared with 0.7.0.

## Release 0.9.1 — Skill selection

The skill describes literature needs in research tasks. The installation guide explains how to test automatic selection and choose a library preference. The [skill selection checks](../tests/skill-routing.md) cover research requests and self-contained tasks in fresh sessions.

## Version 1.1 — Scientific explanations

The [application design](application-design.md#scientific-knowledge) connects each paper's central idea to an ordered explanation and its source evidence. The [review workflow](agent-usage.md#independent-review) checks whether another reader can recover the reasoning from the analysis. Evaluate extraction coverage using questions derived independently from the originals. Report finding retrieval and explanation quality separately.

## Release checks

- Review the skill entry point, command help, errors, and representative responses together. Keep operational instructions short and scientific attribution explicit.
- Run the source and packaged connection tests, the Electron process tests, and a desktop launch with a disposable library.
- Verify the application, command wrappers, and skill package refer to the same release. Check the distribution for library data before sharing it.
