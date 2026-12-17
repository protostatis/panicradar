import { useMemo } from 'react';
import useSEO from './useSEO';
import { canonicalUrl, getSeoRoute, routeStructuredData } from '../content/seoRoutes';

/** Apply SEO metadata from the shared route table with optional live overrides. */
export default function useRouteSEO(path, overrides = {}) {
  const route = useMemo(() => getSeoRoute(path) || {}, [path]);
  const { title, description, url, type, noindex } = overrides;
  const resolved = {
    title: title || route.title,
    description: description || route.description,
    url: url || canonicalUrl(path),
    type: type || route.type || 'website',
    noindex: Boolean(noindex),
  };
  const jsonLd = useMemo(
    () =>
      resolved.noindex
        ? null
        : routeStructuredData({
            ...route,
            path,
            title: resolved.title,
            description: resolved.description,
            type: resolved.type,
          }),
    [route, path, resolved.title, resolved.description, resolved.type, resolved.noindex],
  );
  useSEO({ ...resolved, jsonLd });
}
