# Editorial engine upgrade

## How it works

The scheduled workflow used to assign candidates to three lanes with settings embedded in the collector. It now loads and validates [EDITORIAL_POLICY.md](EDITORIAL_POLICY.md) before collection. The Markdown explains the standards and a fenced JSON block supplies category weights, quality floors, keyword signals, age limits, duplicate threshold, and image target. The optional manual OpenAI generator uses the same loader and includes the policy in its research request.

The scheduled path still reads publisher feeds and public archives. It ranks evidence from headlines and previews, filters stale announcements, matches related headlines, deduplicates source links, and interleaves categories. It retains short publisher excerpts and adds related coverage, social discovery links, and archival context where supported. The existing reader, GitHub Pages artifact, and deployment workflow remain in place.

The new edition adds category IDs, breaking status, edition date, source records, verification status, and optional event or correction information. Old records still render. Git history on the publishing branch remains the archive of record. Each successful production run commits the edition as before. The current file also retains a bounded source-URL history for repeat avoidance. Same-day collection keeps an existing edition, and an empty or failed collection leaves it intact.

The repository schedules runs at **05:17, 06:47, 08:17, and 10:47 Jakarta time**. Those are GitHub Actions start times and can drift. The current workflow does not specify an exact 09:00 publish time. The upgrade leaves those schedules intact.

## Editing and checking the policy

1. Open [EDITORIAL_POLICY.md](EDITORIAL_POLICY.md). Edit the prose for editorial standards and the JSON section for settings the collector can apply directly. Keep the five category IDs. For example, change `daily_target` from `50` to `40` to allocate eight slots per category with equal weights. An allocation is a limit and unused slots may remain empty.
2. Run `python3 -B -m unittest discover -s tests -v` and `npm run check` from the repository root. The fixture tests use temporary output and avoid external requests.
3. Run `npm start` to open the checked-in edition locally. A direct run of `python3 collect-news.py` makes live publisher requests and can replace the local `news.json`. Use a disposable copy for an exploratory collection.

The free path applies machine-readable settings. Prose policies requiring reporting judgment, licensing decisions, or independently sourced background need editorial review. Hot Topics uses publisher reporting and linked discovery leads. It has no direct social feed integration or popularity measurement. Related headlines are leads for comparison, and the collector cannot synthesize independently researched full-length articles from RSS excerpts. The optional OpenAI path can prepare longer drafts with relevant sections and cards. Matching web-search citation URLs confirms that links appeared in search results. Claims still need review.

Automated feeds cannot confirm breaking urgency or geographical relevance. The model reserves a separate classification for editor-confirmed cases, and the automatic collector emits regular categories only. Historical exceptions beyond the configured window also require curated input. No new editor interface is included. The image collector extracts references and preserves available credits and licensing metadata. Newly collected references are linked at source until display permission is established. The reader still displays legacy galleries and handles unavailable images. The edition JSON can support a future ChatGPT export, with no connection to a separate conversation.

## Example story record

This is an illustrative fragment. The test suite generates complete records from fixtures.

```json
{
  "id": "source-example",
  "category": "Hard News · JAKARTA",
  "category_id": "hard_news",
  "breaking": false,
  "edition_date": "2026-12-05",
  "published_iso": "2026-12-04T23:00:00+00:00",
  "title": "Example headline from a test fixture",
  "source_url": "https://publisher.test/fresh",
  "sources": [
    {"url": "https://publisher.test/fresh", "type": "publisher feed"}
  ],
  "images": []
}
```

## Review, deployment, and rollback

1. Review the `editorial-policy-v1` changes alongside the tests. Check the policy settings and browse the local reader before approving the upgrade.
2. When ready, merge the reviewed changes into `main` through the normal GitHub review process. The existing Actions schedule handles generation and Pages delivery. To verify just the website after approval, the existing workflow's `deploy-only` input deploys the current edition.
3. If the upgrade needs to be rolled back, revert its code and documentation changes on `main` through a review. Keep daily edition commits. If the current edition also needs restoration, locate a known-good edition with `git log -- news.json`, restore just that file from the chosen commit, review it, and commit it separately. The publishing workflow can deploy that edition after approval. No history rewrite is necessary.
