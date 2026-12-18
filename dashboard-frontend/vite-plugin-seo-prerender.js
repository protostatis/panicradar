import { mkdirSync, readFileSync, writeFileSync } from 'fs';
import { join } from 'path';
import { learnPageMap } from './src/content/learnPages.js';
import { canonicalUrl, routeStructuredData, seoRoutes } from './src/content/seoRoutes.js';

const escapeHtml = (value = '') =>
  String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');

const replaceMeta = (html, route, template) => {
  let result = html;
  const title = escapeHtml(route.title);
  const description = escapeHtml(route.description);
  const ogTitle = escapeHtml(route.ogTitle || route.title);
  const url = escapeHtml(canonicalUrl(route.path));

  const replaceFirst = (pattern, replacement) => {
    if (!pattern.test(result)) {
      // Meta/tag drift should fail the build instead of shipping duplicate
      // homepage metadata on a deep link.
      throw new Error(`[seo-prerender] Missing required tag in template: ${pattern}`);
    }
    result = result.replace(pattern, replacement);
  };

  replaceFirst(/<title>[^<]*<\/title>/, `<title>${title}</title>`);
  replaceFirst(
    /<meta name="description" content="[^"]*"\s*\/?>/,
    `<meta name="description" content="${description}" />`,
  );
  replaceFirst(
    /<meta property="og:url" content="[^"]*"\s*\/?>/,
    `<meta property="og:url" content="${url}" />`,
  );
  replaceFirst(
    /<meta property="og:title" content="[^"]*"\s*\/?>/,
    `<meta property="og:title" content="${ogTitle}" />`,
  );
  replaceFirst(
    /<meta property="og:description" content="[^"]*"\s*\/?>/,
    `<meta property="og:description" content="${description}" />`,
  );
  replaceFirst(
    /<meta property="og:type" content="[^"]*"\s*\/?>/,
    `<meta property="og:type" content="${route.type === 'article' ? 'article' : 'website'}" />`,
  );
  replaceFirst(
    /<meta name="twitter:title" content="[^"]*"\s*\/?>/,
    `<meta name="twitter:title" content="${ogTitle}" />`,
  );
  replaceFirst(
    /<meta name="twitter:description" content="[^"]*"\s*\/?>/,
    `<meta name="twitter:description" content="${description}" />`,
  );
  replaceFirst(
    /<link rel="canonical" href="[^"]*"\s*\/?>/,
    `<link rel="canonical" href="${url}" />`,
  );

  if (route.noindex) {
    const robotsTag = '<meta name="robots" content="noindex, nofollow" />';
    if (/<meta name="robots"[^>]*>/.test(result)) {
      result = result.replace(/<meta name="robots"[^>]*>/, robotsTag);
    } else {
      result = result.replace('</head>', `    ${robotsTag}\n  </head>`);
    }
  }

  const structured = JSON.stringify(routeStructuredData(route)).replace(/</g, '\\u003c');
  replaceFirst(
    /<script[^>]*id="structured-data"[^>]*>[\s\S]*?<\/script>/,
    `<script id="structured-data" type="application/ld+json">${structured}</script>`,
  );

  const fallback = route.learnSlug ? renderLearnFallback(route.learnSlug) : '';
  if (!result.includes('<div id="root"></div>')) {
    throw new Error('[seo-prerender] Missing empty #root in template');
  }
  result = result.replace('<div id="root"></div>', `<div id="root">${fallback}</div>`);

  // Safety check: every generated document must carry its own canonical/OG URL.
  if (template && route.path !== '/' && result.includes('<meta property="og:url" content="https://panicradar.ai" />')) {
    throw new Error(`[seo-prerender] Deep link kept homepage og:url: ${route.path}`);
  }
  return result;
};

/**
 * Minimal semantic reading fallback for crawlers and the first paint before
 * React mounts. It is generated from the same evergreen content as the page.
 * Live data panels remain client-rendered and are not claimed as static.
 */
function renderLearnFallback(slug) {
  const page = learnPageMap[slug];
  if (!page) return '';
  const sections = page.sections
    .map(
      (section) => `
      <section>
        <h2>${escapeHtml(section.heading)}</h2>
        ${section.paragraphs.map((p) => `<p>${escapeHtml(p)}</p>`).join('')}
        ${
          section.bullets?.length
            ? `<ul>${section.bullets.map((item) => `<li>${escapeHtml(item)}</li>`).join('')}</ul>`
            : ''
        }
      </section>`,
    )
    .join('');
  return `<main class="radar-site max-w-3xl mx-auto px-4 py-10 text-slate-200">
    <article>
      <p><a href="/learn">Back to all guides</a></p>
      <p>${escapeHtml(page.category)} · ${escapeHtml(page.readTime)} · Updated ${escapeHtml(page.updated)}</p>
      <h1>${escapeHtml(page.title)}</h1>
      <p>${escapeHtml(page.intro)}</p>
      <ul>${page.takeaways.map((item) => `<li>${escapeHtml(item)}</li>`).join('')}</ul>
      ${sections}
      <p>Live market readings load in your browser. <a href="/dashboard">Open the live dashboard</a>.</p>
    </article>
  </main>`;
}

function buildSitemap() {
  const urls = seoRoutes
    .filter((route) => !route.noindex)
    .map(
      (route) => `  <url>
    <loc>${escapeHtml(canonicalUrl(route.path))}</loc>
    <lastmod>${escapeHtml(route.lastmod)}</lastmod>
    <changefreq>${escapeHtml(route.changefreq)}</changefreq>
    <priority>${escapeHtml(route.priority)}</priority>
  </url>`,
    )
    .join('\n');
  return `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${urls}
</urlset>
`;
}

export default function seoPrerender() {
  return {
    name: 'seo-prerender',
    closeBundle() {
      // eslint-disable-next-line no-undef -- process is always available in Node/Vite build
      const distDir = join(process.cwd(), 'dist');
      let template;
      try {
        template = readFileSync(join(distDir, 'index.html'), 'utf-8');
      } catch {
        throw new Error('[seo-prerender] dist/index.html not found; cannot generate route metadata.');
      }

      let count = 0;
      for (const route of seoRoutes) {
        if (route.prerender === false) continue;
        const html = replaceMeta(template, route, template);
        if (route.path === '/') {
          writeFileSync(join(distDir, 'index.html'), html);
        } else {
          const dir = join(distDir, route.path.replace(/^\/+/, ''));
          mkdirSync(dir, { recursive: true });
          writeFileSync(join(dir, 'index.html'), html);
        }
        count++;
      }

      writeFileSync(join(distDir, 'sitemap.xml'), buildSitemap());
      console.log(`[seo-prerender] Generated ${count} route HTML files and sitemap.xml.`);
    },
  };
}
