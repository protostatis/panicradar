# PanicRadar Frontend

React 19 + Vite + Tailwind 4 dashboard and public data explainers for
[panicradar.ai](https://panicradar.ai).

## Commands

```bash
npm ci
npm run dev      # Vite dev server on :5173, proxies /api to :8000
npm test         # node:test unit tests for formatting/story/SEO helpers
npm run lint
npm run build    # production bundle plus route HTML and sitemap.xml
```

`npm run build` runs `vite-plugin-seo-prerender.js`, which uses the shared route
table in `src/content/seoRoutes.js` to emit per-route `<title>`, description,
canonical/OG tags, JSON-LD, and `dist/sitemap.xml`. Evergreen `/learn/:slug`
pages also get a semantic HTML reading fallback generated from
`src/content/learnPages.js`; live readings remain client-rendered.

## Structure

- `src/pages/` — route components (`Landing`, `News`, `Dashboard`, `Learn`, ...)
- `src/content/` — evergreen guide copy and shared SEO route metadata
- `src/utils/marketStory.js` — deterministic explanation of the live summary,
  panic breakdown, and source-evidence caveats (unit tested)
- `src/utils/historyExplorer.js` — daily history summaries, axis labels, and CSV
  export for the up-to-two-year sentiment vs BTC explorer (unit tested)
- `src/components/HistoricalExplorer.jsx` — range-controlled daily sentiment vs
  price chart, coverage stats, accessible table, CSV export, and an opt-in
  experimental affine alignment for the July 25, 2026 embedding-model cutover
  (raw scores remain the default and are always preserved)
- `src/hooks/useSEO.js` / `useRouteSEO.js` — client-side metadata updates for SPA
  navigation
- `src/components/` — dashboard charts, news briefing components, and shared UI

The public data pages avoid predictive claims. Fear & Greed is disclosed as an
input to the Panic Score (up to 25 points), unavailable values render as
unavailable, and tied source weights are flagged in the source table.
