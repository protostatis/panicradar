import { useEffect } from 'react';
import { canonicalUrl, routeStructuredData } from '../content/seoRoutes';

const setMeta = (selector, attribute, content) => {
  if (!content) return;
  const tag = document.querySelector(selector);
  if (tag) tag.setAttribute(attribute, content);
};

/**
 * Update document metadata for client-side navigation. Build-time HTML is
 * produced by vite-plugin-seo-prerender from the same route table.
 */
export default function useSEO({
  title,
  description,
  url,
  type = 'website',
  image = 'https://panicradar.ai/og-image.png',
  jsonLd,
  noindex = false,
}) {
  useEffect(() => {
    if (title) {
      document.title = title.includes('PanicRadar') ? title : `${title} | PanicRadar`;
    }

    if (description) {
      setMeta('meta[name="description"]', 'content', description);
    }

    const resolvedUrl = url || canonicalUrl(window.location.pathname);
    const ogTags = {
      'og:title': title,
      'og:description': description,
      'og:url': resolvedUrl,
      'og:type': type,
      'og:image': image,
    };
    for (const [property, content] of Object.entries(ogTags)) {
      setMeta(`meta[property="${property}"]`, 'content', content);
    }

    const twitterTags = {
      'twitter:title': title,
      'twitter:description': description,
      'twitter:image': image,
    };
    for (const [name, content] of Object.entries(twitterTags)) {
      setMeta(`meta[name="${name}"]`, 'content', content);
    }

    const canonical = document.querySelector('link[rel="canonical"]');
    if (canonical) canonical.setAttribute('href', resolvedUrl);

    setMeta(
      'meta[name="robots"]',
      'content',
      noindex ? 'noindex, follow' : 'index, follow',
    );

    const structured =
      jsonLd ||
      (!noindex && title
        ? routeStructuredData({
            path: window.location.pathname,
            title,
            description,
            type,
          })
        : null);
    let script = document.getElementById('structured-data');
    if (!script && structured) {
      script = document.createElement('script');
      script.id = 'structured-data';
      script.type = 'application/ld+json';
      document.head.appendChild(script);
    }
    if (script) {
      if (structured) script.textContent = JSON.stringify(structured);
      else script.remove();
    }
  }, [title, description, url, type, image, jsonLd, noindex]);
}
