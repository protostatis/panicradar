import { readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { canonicalUrl, seoRoutes } from '../src/content/seoRoutes.js';
import { learnPageMap } from '../src/content/learnPages.js';

const root = join(process.cwd(), 'dist');
const escapeHtml = (value = '') =>
  String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
const failures = [];
const expect = (condition, message) => {
  if (!condition) failures.push(message);
};

for (const route of seoRoutes) {
  if (route.prerender === false) continue;
  const file =
    route.path === '/'
      ? join(root, 'index.html')
      : join(root, route.path.replace(/^\/+/, ''), 'index.html');
  expect(existsSync(file), `missing prerendered file for ${route.path}`);
  if (!existsSync(file)) continue;

  const html = readFileSync(file, 'utf-8');
  const url = canonicalUrl(route.path);
  expect(
    html.includes(`<link rel="canonical" href="${url}" />`),
    `canonical mismatch for ${route.path}`,
  );
  expect(
    html.includes(`<meta property="og:url" content="${url}" />`),
    `og:url mismatch for ${route.path}`,
  );
  expect(
    html.includes(`<meta property="og:type" content="${route.type === 'article' ? 'article' : 'website'}" />`),
    `og:type mismatch for ${route.path}`,
  );
  if (route.noindex) {
    expect(
      html.includes('<meta name="robots" content="noindex, nofollow" />'),
      `missing noindex robots meta for ${route.path}`,
    );
  }

  const structuredMatch = html.match(
    /<script id="structured-data" type="application\/ld\+json">([\s\S]*?)<\/script>/,
  );
  expect(Boolean(structuredMatch), `missing structured data for ${route.path}`);
  if (structuredMatch) {
    try {
      const data = JSON.parse(structuredMatch[1]);
      expect(data.url === url, `structured-data URL mismatch for ${route.path}`);
      expect(
        data['@type'] === (route.type === 'article' ? 'Article' : 'WebPage'),
        `structured-data type mismatch for ${route.path}`,
      );
    } catch {
      failures.push(`invalid JSON-LD for ${route.path}`);
    }
  }

  if (route.learnSlug) {
    const page = learnPageMap[route.learnSlug];
    expect(
      html.includes(`<h1>${escapeHtml(page.title)}</h1>`),
      `missing static guide body for ${route.path}`,
    );
    expect(
      html.includes(escapeHtml(page.sections[0].heading)),
      `missing static guide sections for ${route.path}`,
    );
  }
}

const sitemapPath = join(root, 'sitemap.xml');
expect(existsSync(sitemapPath), 'missing dist/sitemap.xml');
if (existsSync(sitemapPath)) {
  const sitemap = readFileSync(sitemapPath, 'utf-8');
  for (const route of seoRoutes) {
    if (route.noindex) {
      expect(
        !sitemap.includes(`<loc>${canonicalUrl(route.path)}</loc>`),
        `sitemap should exclude noindex route ${route.path}`,
      );
    } else {
      expect(
        sitemap.includes(`<loc>${canonicalUrl(route.path)}</loc>`),
        `sitemap missing ${route.path}`,
      );
    }
  }
}

// The player build can be added to dist/game later by its own image build;
// SPA prerender must never emit a /game/index.html that overwrites it.
expect(
  !existsSync(join(root, 'game', 'index.html')),
  'SPA prerender must not write into /game',
);

if (failures.length > 0) {
  console.error('[verify-build] Failed:');
  for (const failure of failures) console.error(` - ${failure}`);
  process.exit(1);
}
console.log(`[verify-build] Verified ${seoRoutes.filter((r) => r.prerender !== false).length} HTML routes and sitemap.xml.`);
