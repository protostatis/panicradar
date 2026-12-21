const finitePoints = (value) =>
  typeof value === 'number' && Number.isFinite(value) ? Math.max(0, value) : 0;

const finiteCount = (value) =>
  typeof value === 'number' && Number.isFinite(value) && value > 0
    ? Math.floor(value)
    : 0;

const finiteNumber = (value) =>
  typeof value === 'number' && Number.isFinite(value) ? value : null;

const percentText = (share) => `${(share * 100).toFixed(1)}%`;
const pointsText = (points) => points.toFixed(1);

/**
 * Largest contribution first; ties keep the API's scoring order.
 */
export const sortPanicComponents = (components = []) => {
  const items = Array.isArray(components) ? components : [];
  return items
    .map((component, index) => ({ component, index }))
    .sort((left, right) => {
      const difference =
        finitePoints(right.component?.points) - finitePoints(left.component?.points);
      return difference !== 0 ? difference : left.index - right.index;
    })
    .map(({ component }) => component);
};

/**
 * Turn the API's additive components into display-ready summaries without
 * changing or re-deriving the score.
 */
export function summarizePanicBreakdown(panic = {}) {
  const components = sortPanicComponents(panic?.components);
  const totalPoints = components.reduce(
    (sum, component) => sum + finitePoints(component?.points),
    0,
  );
  const sharedScale = Math.max(
    1,
    ...components.map((component) => finitePoints(component?.max_points)),
  );

  const fearGreedIndex = finiteNumber(panic?.fear_greed_index);
  const marketComponent = components.find((component) => component?.key === 'market_fear');
  const marketAvailable = Boolean(
    marketComponent && marketComponent.available !== false && fearGreedIndex !== null,
  );
  const marketPoints = finitePoints(marketComponent?.points);
  const redditPoints = components.reduce(
    (sum, component) =>
      component?.key === 'market_fear' ? sum : sum + finitePoints(component?.points),
    0,
  );
  const marketShare = totalPoints > 0 ? marketPoints / totalPoints : 0;
  const redditShare = totalPoints > 0 ? redditPoints / totalPoints : 0;
  const sourceLead =
    totalPoints <= 0
      ? 'none'
      : marketAvailable && marketShare > 0.5
        ? 'market'
        : redditShare > 0.5
          ? 'reddit'
          : 'mixed';

  const totalPosts = finiteCount(panic?.total_posts);
  const bearishPosts = Math.min(totalPosts, finiteCount(panic?.bearish_posts));
  const bullishPosts = Math.min(
    Math.max(0, totalPosts - bearishPosts),
    finiteCount(panic?.bullish_posts),
  );
  const neutralPosts = Math.max(0, totalPosts - bearishPosts - bullishPosts);
  const shareOfPosts = (count) => (totalPosts > 0 ? count / totalPosts : 0);
  const noBearish = totalPosts > 0 && bearishPosts === 0;
  const averageSentiment = finiteNumber(panic?.avg_sentiment);
  const baselineSentiment = finiteNumber(panic?.baseline_sentiment);
  const baselineWindowDays = finiteCount(panic?.baseline_window_days) || 7;
  const bearishThreshold = finiteNumber(panic?.bearish_threshold);
  const baselineShift =
    averageSentiment !== null && baselineSentiment !== null
      ? {
          available: true,
          average: averageSentiment,
          baseline: baselineSentiment,
          delta: averageSentiment - baselineSentiment,
          windowDays: baselineWindowDays,
        }
      : {
          available: false,
          average: averageSentiment,
          baseline: baselineSentiment,
          delta: null,
          windowDays: baselineWindowDays,
        };
  const activity = {
    ratio: finiteNumber(panic?.activity_ratio),
    baselineDailyPosts: finiteNumber(panic?.baseline_daily_posts),
    sampleConfidence: panic?.sample_confidence || null,
    regime: panic?.crowd_regime || null,
    regimeLabel: panic?.crowd_regime_label || null,
    excludedNonMarketPosts: finiteCount(panic?.excluded_non_market_posts),
  };

  let headline;
  if (totalPoints <= 0) {
    headline = 'No inputs are adding points today';
  } else if (sourceLead === 'market') {
    headline = noBearish
      ? 'Market fear dominates, but Reddit shows no bearish posts'
      : 'Market fear dominates today’s score';
  } else if (sourceLead === 'reddit') {
    headline = marketAvailable
      ? 'Reddit sentiment drives today’s score'
      : 'No market reading; Reddit inputs drive today’s score';
  } else {
    headline = 'No single input dominates today’s score';
  }

  let summary;
  if (totalPoints <= 0) {
    summary =
      totalPosts > 0
        ? `All inputs awarded 0 points across ${totalPosts} scored Reddit posts.`
        : 'No scored Reddit posts are available for this window.';
  } else if (sourceLead === 'market') {
    const sampleSentence =
      totalPosts > 0
        ? noBearish
          ? `None of the ${totalPosts} sampled Reddit posts crossed the bearish threshold.`
          : `${bearishPosts} of ${totalPosts} sampled Reddit posts crossed the bearish threshold.`
        : 'No scored Reddit posts are available.';
    summary = `Market fear supplies ${percentText(marketShare)} of today’s score (${pointsText(marketPoints)} of ${pointsText(totalPoints)} awarded points). ${sampleSentence}`;
  } else if (sourceLead === 'reddit') {
    const marketSentence = marketAvailable
      ? `Market fear adds ${pointsText(marketPoints)} points.`
      : 'Fear & Greed is unavailable and adds no points.';
    summary = `Reddit inputs supply ${percentText(redditShare)} of today’s score (${pointsText(redditPoints)} of ${pointsText(totalPoints)} awarded points across ${totalPosts} scored posts). ${marketSentence}`;
  } else {
    const marketSentence = marketAvailable
      ? `market fear ${percentText(marketShare)}`
      : 'market fear unavailable';
    summary = `Awarded points are split between ${marketSentence} and Reddit inputs ${percentText(redditShare)}.`;
  }

  return {
    components,
    totalPoints,
    sharedScale,
    sourceLead,
    headline,
    summary,
    sources: [
      {
        key: 'market',
        label: 'Market fear',
        points: marketPoints,
        share: marketShare,
        available: marketAvailable,
        isLead: sourceLead === 'market',
        detail:
          marketAvailable && fearGreedIndex !== null
            ? `Fear & Greed ${fearGreedIndex}/100 · external input`
            : 'Fear & Greed unavailable',
      },
      {
        key: 'reddit',
        label: 'Reddit inputs',
        points: redditPoints,
        share: redditShare,
        available: true,
        isLead: sourceLead === 'reddit',
        detail: `${totalPosts} scored posts · ${bearishPosts} bearish`,
      },
    ],
    sentiment: {
      total: totalPosts,
      bearish: { count: bearishPosts, share: shareOfPosts(bearishPosts) },
      neutral: { count: neutralPosts, share: shareOfPosts(neutralPosts) },
      bullish: { count: bullishPosts, share: shareOfPosts(bullishPosts) },
    },
    baselineShift,
    bearishThreshold,
    activity,
  };
}

/**
 * Add the plain-language clarification that the API's threshold labels imply.
 */
export const explainPanicComponent = (component, panic) => {
  const points = finitePoints(component?.points);
  const bearishPosts = finiteCount(panic?.bearish_posts);
  if (
    component?.key === 'negative_intensity' &&
    bearishPosts === 0 &&
    points > 0
  ) {
    return 'Some posts were mildly negative, but none crossed the bearish threshold.';
  }
  return component?.detail || '';
};
