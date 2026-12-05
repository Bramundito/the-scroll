# Editorial engine and archive

## How the edition is researched

Both generators read [EDITORIAL_POLICY.md](EDITORIAL_POLICY.md). The scheduled free collector uses five regular categories and targets up to 50 worthwhile stories. Significant immediate developments belong in Hard News. Breaking-news functionality is deferred.

[The source registry](source_registry.py) lists discovery endpoints, publisher, subject, and relevance. It keeps the original RSS and public WordPress sources and adds CNN Indonesia, Al Jazeera, NASA, ScienceDaily, The Verge, WIRED, and Smithsonian Magazine. These additional feed routes are candidates until a publisher responds successfully. Each run logs the endpoint, relevance, accessibility, and parse or extraction outcomes.

RSS and Atom supply discovery leads. The collector checks selected original article pages on registered hosts when robots rules and publisher settings permit it. It can retain a short publisher description and citations to official documents, research, and other pages directly linked by a report. It labels these stories as previews even when the original page was accessible. An HTTPS link, accessible page, or cited reference does not independently substantiate a claim. Original summaries that synthesize several sources still require an editor or separately approved processing, such as a human review queue, a locally hosted summarization model evaluated against citations, or the existing optional OpenAI path. The scheduled collector remains free of paid API calls.

When adding a source, find its feed or public API from the publisher, verify the response and terms, and add one row under the appropriate subject. Keep [the policy](EDITORIAL_POLICY.md) as the authority for selection rules. Publisher endpoints still to investigate include Detik, Kompas, Tempo, Tirto, Katadata, Reuters, AP, CNA, Casa Indonesia, Ikatan Arsitek Indonesia, ArchDaily, Core77, Creative Review, Harper’s Bazaar and its Indonesia edition, Vogue, Dazed, Hypebeast, Atlas Obscura, The Conversation, Resident Advisor, Bandcamp Daily, Campaign, Marketing Interactive, Ads of the World, and agency or studio portfolios. Instagram and X are discovery or firsthand links from reports. The collector does not log in or query private content.

## Photos

The gallery contains images that render. The collector considers the publisher’s article images and, when a story links a specific Wikimedia Commons file, uses its public file metadata to look for a licensed alternative. It checks distinct URLs, supported image response types, and known reuse licenses. Attribution and license links are available with each displayed image. Seven remains the preferred maximum per story. Browser errors advance to the next candidate, and an empty gallery collapses. The collector cannot verify visual relevance automatically across unrelated photos and does not run a keyword image search. Images with unknown display permissions are omitted from new galleries. Legacy image references remain in older data and are shown only if they load. No image binaries are stored in the project.

## Static archive

`archive/index.json` maps each edition date to its file, story count, categories, and interest tags. Paths are relative to the index. The current date resolves to `../news.json`. Earlier days have one JSON snapshot per date. The snapshots retain story text, metadata, original source links, and media references. The latest recoverable committed version of each historical date seeds missing snapshots on the first run. Same-day reruns reuse the same date. Git history retains earlier versions and the original edition commits, and the site still opens the current edition by default. The workflow builds and publishes the index and snapshots with the site.

## Jakarta publication target

The draft workflow starts collection at **04:40 Asia/Jakarta (WIB)**, which is **21:40 UTC on the preceding day**. A successful run that finishes in the 30 minutes before **05:00 WIB** waits for that time before committing and deploying. Backups start at **05:17, 06:47, 08:17, and 10:47 WIB**. A retry skips collection once that date has an edition and can retry Pages deployment. GitHub queueing, source failures, and deployment duration can move actual availability past 05:00.

GitHub run history showed both scheduled and dispatch runs. The external cron-job.org job settings could not be verified. When approving the schedule, sign in to cron-job.org, open the existing THE SCROLL dispatch job, and edit **Schedule** to run every day at **04:40** in **Asia/Jakarta**. If the job uses UTC, use **21:40 UTC every day**. Keep the existing request URL, method, headers, credentials, and body. For a direct GitHub dispatch, the existing workflow should receive `ref: main` and `inputs.mode: generate`. Save the schedule without a manual test dispatch. GitHub’s built-in schedule can serve as the sole trigger if you decide to disable the external job. The separate ChatGPT automation has its own schedule.

## Local checks and trial

- Run `python3 -B -m unittest discover -s tests -v` and `npm run check` from the repository root.
- For a live trial, create a temporary directory and run `python3 -B collect-news.py --output /path/to/temporary/news.json`. Use a fresh output path to exercise collection even when today's production edition exists. The trial requires the cloud environment or local network to reach the approved publishers and their public resources. Review logged failures before trusting coverage.
- To exercise archive creation, run `python3 archive_editions.py --root /path/to/disposable/checkout` in a checkout with Git history. Read `archive/index.json` and open the JSON path for a prior date. Use `--backfill` to fill any missing dates from available history.
- Run `npm start` to review the existing reader. To preview a successful trial, copy the site files and server into the trial directory alongside its `news.json`, then run `node server.mjs` there.

## Review, deployment, and rollback

Review draft PR #1 on `editorial-system-v1` before merging into `main`. After approval, the existing GitHub Actions workflow handles generation and Pages delivery. The `deploy-only` input publishes the current edition and its archive without collecting new articles.

If a rollback is needed, revert the code and workflow changes through a reviewed commit while retaining daily edition and archive commits. To restore a known-good edition, use `git log -- news.json`, restore just that file from the intended commit, and review it before deployment.

## Live validation on GitHub Actions

Draft PR #1 has a separate **Editorial live validation** workflow. It runs on GitHub-hosted Ubuntu after updates to the same-repository `editorial-system-v1` PR, checks out the exact PR head SHA, and grants only `contents: read`. It writes the trial to a fresh runner temporary directory. The trial uses public sources and no paid API. It never dispatches or invokes the publishing workflow.

Use the **Checks** tab of PR #1 to open the run and download `editorial-trial-edition`, `editorial-validation-reports`, and `editorial-preview` under **Artifacts**. Reports include endpoint outcomes, regression results, policy checks, and article-depth and gallery metrics. If collection fails, only diagnostic artifacts are expected. To repeat a completed run, use **Re-run all jobs** from that validation run. If the first run is awaiting approval, use **Approve and run** on the PR check if GitHub offers it. To trigger another run at a new revision, push a reviewed change to `editorial-system-v1`. The workflow does not provide a manual dispatch on `main`.

The report probes priority publisher homepages and same-host RSS declarations. A reachable homepage does not establish a working feed. It also samples Openverse, the NASA Image and Video Library, and Met Open Access as possible image discovery routes. Those probes do not enable auto-selection. Verify license, attribution, restrictions, subject match, and image hosting on the original record before use. NASA items require per-item review for third-party rights and other restrictions. Openverse results can have stale links or inaccurate license metadata. Met records marked public domain are useful for collection subjects when the image matches the story.
