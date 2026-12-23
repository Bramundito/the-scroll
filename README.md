# THE SCROLL — GitHub Pages edition

THE SCROLL is a **static website**. Once deployed, only `news.json` needs to be replaced to publish new content. The website reads it on each page load.

## Publish to GitHub Pages

1. Open the GitHub repository `Bramundito/the-scroll`.
2. Click **Add file → Upload files**.
3. **Open the unzipped `the-scroll-github-ready` folder**, select all nine files *inside* it, and drag those files (not the ZIP or parent folder) into the upload area. Keep all nine files at the root of the repository alongside any existing `README.md`.
4. Commit changes to the `main` branch. Allow GitHub Pages to deploy, then open `https://bramundito.github.io/the-scroll/`.
5. Test the story navigation and images on desktop and mobile.

The site requires these four files side-by-side at the repository root:

- `index.html` — website structure
- `styles.css` — site appearance
- `app.js` — rendering, scrolling and interactions; reads `./news.json`
- `news.json` — the ONLY edition content (text, facts, links and remotely hosted image references)

Other files are optional development references, not needed by GitHub Pages:

- `editorial-prompt.md` — separate instructions for future AI news creation
- `server.mjs` and `package.json` — optional local development server (`npm start`)
- `validate-news.mjs` — optional structural data check (`npm run check`)

## Updating stories

To change the edition, replace **only** `news.json` with a new JSON file matching the same format. Keep the filename exactly `news.json`, no `(1)` or `.txt` suffix. GitHub Pages will redeploy when you commit manual changes to `main`.

## Important notes

- The validator checks file structure and HTTPS link formatting. Factual accuracy, image availability, licensing, and source quality require separate review. Do an editorial review before treating it as verified news.
- Images are external URLs and can break, be blocked by their host, or have reuse restrictions. The reader provides labeled visual fallbacks.
- Your repository and the GitHub Pages website are public. Never put private API keys or credentials into any of these files.
- GitHub Pages serves HTML, CSS, JS and JSON but **does not run `server.mjs`**. `npm start` is only for local preview, not for website hosting.

### Editorial policy and daily publishing

[EDITORIAL_POLICY.md](EDITORIAL_POLICY.md) holds the editorial standards and editable settings. The scheduled GitHub Actions workflow runs the free Python publisher-feed collector. See [the upgrade guide](EDITORIAL_UPGRADE.md) for local testing, the current schedule, and deployment and rollback steps. The optional manual OpenAI generator uses the same policy and requires separate API billing.
