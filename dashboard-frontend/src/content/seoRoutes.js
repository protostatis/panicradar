import { learnPages } from './learnPages.js';

export const SITE_URL = 'https://panicradar.ai';

export const canonicalUrl = (path) => {
  if (!path || path === '/') return SITE_URL;
  const normalized = `/${String(path).replace(/^\/+|\/+$/g, '')}`;
  const trailing = String(path).endsWith('/') ? '/' : '';
  return `${SITE_URL}${normalized}${trailing}`;
};

export const seoRoutes = [
  {
    path: '/',
    title: 'PanicRadar — Crypto Sentiment & Market Fear Explained',
    description:
      'Understand today’s crypto fear and greed: live price, Reddit Panic Score with its five inputs, volatility, and clear limits. Free, no account required.',
    ogTitle: 'Crypto market fear, with the math in view | PanicRadar',
    changefreq: 'hourly',
    priority: '1.0',
    lastmod: '2026-12-17',
  },
  {
    path: '/news',
    title: 'Daily Crypto Briefing — Signals & Market Context | PanicRadar',
    description:
      'Read the daily crypto briefing: sourced market signals, why they matter, and the context behind the move. Open sources and plain-English interpretation.',
    ogTitle: 'Today’s crypto intelligence briefing | PanicRadar',
    changefreq: 'daily',
    priority: '0.9',
    lastmod: '2026-12-17',
  },
  {
    path: '/dashboard',
    title: 'Live Crypto Sentiment Dashboard & Panic Score | PanicRadar',
    description:
      'Track the 24-hour Panic Score breakdown, crypto Fear & Greed, BTC volatility, crowd charts, and source evidence with timestamps and limitations shown.',
    ogTitle: 'Live crypto crowd-risk dashboard | PanicRadar',
    changefreq: 'hourly',
    priority: '0.9',
    lastmod: '2026-12-17',
  },
  {
    path: '/portfolio',
    noindex: true,
    title: 'Historical Model Portfolio — Replay Backtests | PanicRadar',
    description:
      'Replay-backed historical allocations and performance for Macro Allocator and Adaptive Core against Fixed Mix 60/30/10. Research backtests only — not live signals or investment advice.',
    ogTitle: 'Historical Model Portfolio — replay backtests | PanicRadar',
    changefreq: 'monthly',
    priority: '0.5',
    lastmod: '2026-12-18',
  },
  {
    path: '/portfolio/replay',
    noindex: true,
    title: 'Crypto Portfolio Replay — Research Preview | PanicRadar',
    description:
      'Walk-forward research replay comparing Adaptive Core and Macro Allocator with fixed-mix, equal-weight, momentum and single-asset benchmarks. Backtest research only — not investment advice.',
    ogTitle: 'Crypto Portfolio Replay — research preview',
    changefreq: 'weekly',
    priority: '0.5',
    lastmod: '2026-12-18',
  },
  {
    path: '/portfolio/full',
    noindex: true,
    title: 'PanicRadar Model Portfolio — Full Mock Comparison',
    description:
      'Earlier full mock of the PanicRadar Model Portfolio concept: allocation, decision explainer, illustrative performance, decision log, and learned-policy explainer. Sample data only — not financial advice.',
    ogTitle: 'PanicRadar Model Portfolio — full mock comparison',
    changefreq: 'monthly',
    priority: '0.2',
    lastmod: '2026-12-18',
  },
  {
    path: '/learn',
    title: 'Crypto Sentiment Guides: Panic Score & Fear & Greed | PanicRadar',
    description:
      'Plain-English guides to crypto market fear: how the Panic Score is calculated, how it differs from Fear & Greed, and a checklist for reading sentiment data.',
    ogTitle: 'Learn to read crypto sentiment | PanicRadar',
    changefreq: 'monthly',
    priority: '0.8',
    lastmod: '2026-12-17',
  },
  ...learnPages.map((page) => ({
    path: `/learn/${page.slug}`,
    title: page.seoTitle,
    description: page.description,
    ogTitle: page.title,
    changefreq: 'monthly',
    priority: '0.8',
    lastmod: page.updated,
    type: 'article',
    learnSlug: page.slug,
  })),
  {
    path: '/sources',
    title: 'Crypto Sentiment Sources: Accuracy & Sample Sizes | PanicRadar',
    description:
      'Inspect tracked crypto discussion sources, historical accuracy, sample counts, and provisional weights. Small samples and limitations are shown explicitly.',
    ogTitle: 'Crypto sentiment source evidence | PanicRadar',
    changefreq: 'daily',
    priority: '0.7',
    lastmod: '2026-12-17',
  },
  {
    path: '/beliefs',
    title: 'Bayesian Sentiment Beliefs & Source Comparison | PanicRadar',
    description:
      'Explore PanicRadar’s source sentiment histories, similarity features, and observed accuracy. Model outputs are presented as evidence, not guaranteed predictions.',
    ogTitle: 'Bayesian source beliefs | PanicRadar',
    changefreq: 'daily',
    priority: '0.6',
    lastmod: '2026-12-17',
  },
  {
    path: '/blog',
    title: 'Research Log — Crypto Sentiment & Data Audits | PanicRadar',
    description:
      'Read what we learn building PanicRadar, including the audit that found our sentiment engine was measuring itself. Research on weighting, causality, and limits.',
    ogTitle: 'Crypto sentiment research log | PanicRadar',
    changefreq: 'weekly',
    priority: '0.8',
    lastmod: '2026-12-19',
  },
  {
    path: '/blog/adaptive-core-research',
    title: 'Inside Adaptive Core: Cash Cushion, Drawdowns & Peaks | PanicRadar',
    description:
      'How PanicRadar’s Adaptive Core weekly GA-LSTM allocator uses a cash cushion to reduce crypto drawdowns while still participating in historical market peaks.',
    ogTitle: 'Inside Adaptive Core: cash cushion, drawdowns, and peaks',
    type: 'article',
    changefreq: 'monthly',
    priority: '0.8',
    lastmod: '2026-12-19',
  },
  {
    path: '/blog/introducing-model-portfolio',
    title: 'Introducing PanicRadar’s Model Portfolio',
    description:
      'Replay weekly BTC, ETH, and USD allocations from two models, then see how PanicRadar plans to publish paper portfolios before the results are known.',
    ogTitle: 'Introducing PanicRadar’s Model Portfolio',
    type: 'article',
    changefreq: 'monthly',
    priority: '0.8',
    lastmod: '2026-12-18',
  },
  {
    path: '/blog/measuring-ourselves',
    title: 'Our Sentiment Engine Was Measuring Itself | PanicRadar',
    description:
      'After 29,000 crawls, we audited our AI sentiment pipeline: coin-flip source accuracy, biased scoring, noisy labels, and what we changed in response.',
    ogTitle: 'The day we realized our sentiment engine was measuring itself',
    type: 'article',
    changefreq: 'monthly',
    priority: '0.8',
    lastmod: '2026-07-23',
  },
  {
    path: '/blog/gp-beta-correlated-sampling',
    title: 'Teaching Our Crawler That Reddit Communities Are Related | PanicRadar',
    description:
      'How we used a Gaussian Process to share knowledge between correlated Reddit sources and allocate crawl effort with correlated Thompson Sampling.',
    ogTitle: 'Correlated Bayesian sampling across Reddit communities',
    type: 'article',
    changefreq: 'monthly',
    priority: '0.7',
    lastmod: '2026-02-07',
  },
  {
    path: '/blog/looking-for-partners',
    title: 'Looking for Affiliate Partners | PanicRadar',
    description:
      'PanicRadar is seeking affiliate partners to help grow its crypto sentiment intelligence platform. Learn how the partnership program works.',
    ogTitle: 'Partner with PanicRadar',
    type: 'article',
    changefreq: 'monthly',
    priority: '0.4',
    lastmod: '2026-02-04',
  },
  {
    path: '/blog/causal-analysis-findings',
    title: 'Does Reddit Sentiment Move Crypto Prices? | PanicRadar',
    description:
      'Our early Granger analysis found price tended to lead Reddit sentiment. Read the finding, its caveats, and what it changed in how we present signals.',
    ogTitle: 'Does Reddit sentiment move crypto prices?',
    type: 'article',
    changefreq: 'monthly',
    priority: '0.7',
    lastmod: '2026-02-04',
  },
  {
    path: '/about',
    title: 'Methodology & Limitations — How PanicRadar Works',
    description:
      'How PanicRadar collects crypto sentiment, calculates the Panic Score, handles missing data, and documents what its models can and cannot establish.',
    ogTitle: 'PanicRadar methodology and limits',
    changefreq: 'monthly',
    priority: '0.6',
    lastmod: '2026-12-17',
  },
  {
    path: '/game/',
    title: 'BlockCoined — Free Multiplayer Strategy Game',
    description:
      'Play BlockCoined, a free multiplayer match-3 strategy game from PanicRadar.',
    ogTitle: 'BlockCoined — play now',
    changefreq: 'monthly',
    priority: '0.3',
    lastmod: '2026-07-19',
    prerender: false,
  },
];

export const getSeoRoute = (path) =>
  seoRoutes.find((route) => route.path === path) || null;

export const routeStructuredData = (route) => {
  const url = canonicalUrl(route.path);
  const base = {
    '@context': 'https://schema.org',
    '@type': route.type === 'article' ? 'Article' : 'WebPage',
    name: route.title,
    headline: route.type === 'article' ? route.ogTitle || route.title : undefined,
    description: route.description,
    url,
    isPartOf: {
      '@type': 'WebSite',
      name: 'PanicRadar.ai',
      url: SITE_URL,
    },
    publisher: {
      '@type': 'Organization',
      name: 'PanicRadar.ai',
      url: SITE_URL,
    },
  };
  if (route.lastmod) base.dateModified = route.lastmod;
  if (route.type === 'article') base.datePublished = route.lastmod;
  if (route.learnSlug) {
    base.mainEntityOfPage = url;
    base.articleSection = 'Crypto sentiment guide';
  }
  return base;
};
