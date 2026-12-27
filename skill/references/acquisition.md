# Find and import full texts

## Identify the paper

Use the user's requested sources and scope. Search independently online for new work. Follow the publisher record, citations and repository links. Search the original title and an English title when available. Use title, authors and year to distinguish related works.

From the installed skill directory, `python scripts/find_papers.py "public title or topic" --limit 5` searches OpenAlex. A digital object identifier or its doi.org address selects one work. The helper sends the search terms to OpenAlex and keeps school settings local. If Python or OpenAlex is unavailable, use scholarly web search and the publisher directly.

Compare candidates with `papermaster search "10.…" --field doi --phrase --fields title,authors,year,doi,version_type,file_path`. Compare the full identifier. Also try a distinctive title phrase with `--field title` when identifiers differ or are missing. Reuse the requested version when present. For an explicit list, keep track of each requested paper until it is accounted for.

## Confirm one list in chat

Use the Windows browser extension and native host bundled with PaperMaster 1.8.0. Honor requests for links only or no library changes. Select the papers first. From the installed skill directory, run `python scripts/download_papers.py submit selected.json` once. Use `submit -` to read standard input. The input is a JSON array of selected `find_papers.py` records, digital object identifiers or objects such as these.

```json
[
  "10.1371/journal.pone.0000308",
  {"title": "Attention Is All You Need", "url": "https://arxiv.org/pdf/1706.03762"}
]
```

For an IEEE Xplore article, supply its title and `publication` link in the form `https://ieeexplore.ieee.org/document/NUMBER/`, or its digital object identifier. For an independent file, supply `title` and `url`. Use stable public links and include known open copies. Use sources authorized for this workflow. Respect the [publisher's terms](https://ieeexplore.ieee.org/Xplorehelp/overview-of-ieee-xplore/terms-of-use). Institutional sign-in alone does not grant permission for automated downloads.

For ScienceDirect, Springer Nature Link, Nature, Wiley Online Library, ACM Digital Library, ACS Publications, Taylor & Francis Online and SAGE Journals, supply the title and canonical publisher article page in `publication` or `landing_page`. Include the digital object identifier in `doi` when available. For ScienceDirect prefer the article address containing the publisher item identifier. Keep signed file addresses and login links out of the queue.

The helper resolves missing public records through OpenAlex and looks up IEEE and ScienceDirect article identifiers through Crossref. Submission saves a local `draft`. Keep its `batch` value for all subsequent commands. The browser cannot start a draft.

1. Show the count, each title and its proposed sources in the current chat. Ask the user once to approve downloading and importing this list. Leave the draft untouched while awaiting an explicit answer.
2. After the user approves that list, run `python scripts/download_papers.py confirm BATCH`. The agent conveys the decision to the local host. The extension requires no interaction. If the user declines or requests changes, run `python scripts/download_papers.py cancel BATCH`. For changes, prepare and present a new draft.
3. Check `python scripts/download_papers.py status BATCH` through `queued` and `running` until `complete`. A queued batch waits for the browser connection. On Windows, confirmation and resumption start Microsoft Edge without a foreground window if it is the configured browser and is stopped. Allow time for the extension to connect. Keep the same batch identifier across interruptions.

Each paper reports `imported`, `reused`, `trashed`, `unavailable` or `failed`. Inspect `source`, `errors` and `warnings` before reporting results. A completed batch may include missing files. A record in the recycle bin stays there. Reuse the returned identifiers for verification.

The helper ranks the final publication first, followed by Early Access, the accepted manuscript and a preprint. It also tries unclassified copies. For IEEE papers it checks the publisher for the latest version when no version is reported, and looks for separate preprint records with the same title and first author. For a known direct file version, supply `version_type` with `url`. Use `article_version` for the publisher link when providing both. These preferences guide the download order. Verify the version against the file and report the best available copy.

Let the extension close an unattended Edge session it started after all approved lists finish. Leave existing browsers, user windows and verification prompts open. The native host tries public files directly and uses a configured proxy after connection failures. Transfers run sequentially. Access challenges and rate limits stop further requests to that source in the batch. The host continues with independent copies.

## Resume after sign-in

Check `python scripts/find_papers.py --access` locally. With automatic sign-in enabled and an identity provider configured, IEEE Xplore, ScienceDirect, Springer Nature Link, Nature and Wiley can initiate institutional sign-in once per platform in an approved list. Only the supported Zhejiang University of Technology form can use an account saved in Windows Credential Manager. Other schools use their existing single sign-on session or require the user to sign in. The remaining platforms use existing publisher sessions. A school name alone does not establish access. Keep credentials out of messages, arguments, files and logs. If verification is required, let the user complete it in the browser.

After access is restored or the user enables automatic sign-in, run `python scripts/download_papers.py resume BATCH`. For `school page timed out` before a saved account was requested, resume once. For transfer timeouts, the same command resumes only interrupted downloads. Wait for the original browser profile to pick up the work. Keep the same approval and monitor `status BATCH`. Leave completed papers in place. Do not loop on access failures or retry rate limits. Report the obstacle and article link for unresolved papers.

## Verify the library and handle separately supplied files

Use a task-specific temporary directory or the path returned by the downloader. Exclude login pages, supplements and incomplete transfers. For each paper, verify the title, full byline across line breaks, publication details and identifier on the article itself. A repository's `reported_version` can disagree with the file. Check the publication notice and suggested citation on the article before assigning a version. Keep user files and unrelated downloads untouched.

Prefer importing each verified group promptly with `papermaster import "first.pdf" "second.pdf"`. For a known source, use `papermaster import "paper.pdf" --metadata "source.json"` with a stable public link in `source_urls` and the verified `version_type`. Omit unsupported or uncertain values. Inspect `results` and `errors` even on partial success. Retain failed downloads for recovery.

Read back `papermaster show ID --fields title,authors,year,venue,doi,version_type,file_path,page_count,revision`. Check the managed copy and [correct verified errors](agent-usage.md#verify-and-correct-an-import). Use a managed copy for further reading. Remove only temporary copies created by this task after confirming the managed copy exists and matches its size, unless the user wants separate downloads.

Report imported identifiers, reused records and any different versions. For a paper still missing, give its title, stable link and the observed obstacle. Offer the relevant choice, such as signing in, supplying a file or accepting an earlier version. Leave unresolved papers out of the library and any download queue.
