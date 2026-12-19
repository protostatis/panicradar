import test from 'node:test';
import assert from 'node:assert/strict';
import { learnPageMap, learnPages } from '../content/learnPages.js';
import { canonicalUrl, getSeoRoute, routeStructuredData, seoRoutes } from '../content/seoRoutes.js';

test('every evergreen guide has unique metadata and structured data', () => {
  const paths = new Set();
  for (const page of learnPages) {
    const path = `/learn/${page.slug}`;
    const route = getSeoRoute(path);
    assert.ok(route, `missing route for ${path}`);
    assert.ok(!paths.has(path), `duplicate path ${path}`);
    paths.add(path);
    assert.ok(route.title.length >= 35 && route.title.length <= 75, `title length ${path}`);
    assert.ok(route.description.length >= 80, `description length ${path}`);
    const structured = routeStructuredData(route);
    assert.equal(structured['@type'], 'Article');
    assert.equal(structured.url, `https://panicradar.ai${path}`);
    assert.equal(structured.dateModified, page.updated);
  }
});

test('sitemap route paths are unique and have canonical-safe URLs', () => {
  const paths = seoRoutes.map((route) => route.path);
  assert.equal(new Set(paths).size, paths.length);
  for (const route of seoRoutes) {
    const url = canonicalUrl(route.path);
    assert.match(url, /^https:\/\/panicradar\.ai(\/|$)/);
    assert.ok(route.lastmod, `lastmod missing for ${route.path}`);
    assert.ok(route.changefreq && route.priority, `sitemap fields missing for ${route.path}`);
  }
  assert.equal(canonicalUrl('/'), 'https://panicradar.ai');
  assert.equal(canonicalUrl('/news'), 'https://panicradar.ai/news');
  assert.equal(canonicalUrl('/game/'), 'https://panicradar.ai/game/');
});

test('previously missing SEO routes are present', () => {
  for (const path of [
    '/news',
    '/blog/measuring-ourselves',
    '/blog/adaptive-core-research',
    '/learn',
    '/learn/panic-score',
    '/learn/fear-and-greed',
    '/learn/reading-crypto-sentiment',
  ]) {
    assert.ok(getSeoRoute(path), `missing SEO route ${path}`);
  }
});

test('research portfolio previews are marked noindex', () => {
  for (const path of ['/portfolio', '/portfolio/replay', '/portfolio/full']) {
    const route = seoRoutes.find((r) => r.path === path);
    assert.ok(route, `missing SEO route ${path}`);
    assert.equal(route.noindex, true, `${path} should be noindex while research preview`);
  }
});

test('unknown or prototype-like guide slugs do not resolve', () => {
  assert.equal(learnPageMap.constructor, undefined);
  assert.equal(learnPageMap.toString, undefined);
  assert.equal(learnPageMap.__proto__, undefined);
  assert.equal(learnPageMap['reading-crypto-sentiment'].slug, 'reading-crypto-sentiment');
});

test('navigational pages do not claim predictive accuracy in their metadata', () => {
  for (const route of seoRoutes) {
    const text = `${route.title} ${route.description}`.toLowerCase();
    assert.doesNotMatch(text, /before the move|marks bottoms|marks tops|guaranteed returns/);
  }
});
