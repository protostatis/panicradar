/**
 * Evergreen explainer content. Kept as plain data so both the React pages and
 * the build-time HTML prerender use one source of truth.
 */
export const learnPages = [
  {
    slug: 'panic-score',
    title: 'What is the Panic Score?',
    navTitle: 'The Panic Score',
    category: 'Indicator guide',
    readTime: '5 min read',
    updated: '2026-12-17',
    seoTitle: 'Crypto Panic Score Explained: The 5 Inputs | PanicRadar',
    description:
      'See how PanicRadar’s 0–100 crypto Panic Score is calculated from Reddit sentiment and market fear, what each component contributes, and what it cannot tell you.',
    intro:
      'The Panic Score is a 0–100 reading of fear in a specific slice of crypto discussion: scored Reddit posts from the last 24 hours, placed next to recent market fear. It is a description of current conditions, not a prediction that prices will fall or rebound.',
    takeaways: [
      'The score is built from five additive inputs and caps at 100.',
      'Fear & Greed can supply up to 25 of the 100 points, so the two readings are not independent.',
      'A high score means more fear inputs are present — not that a bottom has arrived.',
    ],
    sections: [
      {
        heading: 'What goes into the 24-hour score',
        paragraphs: [
          'Each request to the panic-score endpoint reads recent Reddit posts with a valid sentiment score. It compares the current 24 hours with the previous seven-day window for its baseline. Market fear is read from the latest Fear & Greed observation.',
        ],
        bullets: [
          'Bearish post share — up to 25 points: the share of scored Reddit posts below -0.10 sentiment.',
          'Shift vs 7-day baseline — up to 25 points: how much more negative today’s average is than the baseline.',
          'Negative post intensity — up to 20 points: how strongly the negative posts are, capped at an average of -0.30.',
          'Market fear context — up to 25 points: lower Fear & Greed readings contribute more points.',
          'Explicit fear language — up to 5 points: posts containing literal fear-phrase triggers.',
        ],
      },
      {
        heading: 'How the live breakdown shows the split',
        paragraphs: [
          'The live breakdown sorts inputs by the points they contribute and separates external market fear from the Reddit sample. A market-led score can therefore sit beside zero bearish Reddit posts: the shares describe where awarded points came from, not independent confirmation.',
          'Negative post intensity averages every post below zero, while the bearish share counts only posts below -0.10. Some mildly negative posts can add intensity points even when no post crosses the bearish threshold.',
        ],
      },
      {
        heading: 'How to read the bands',
        paragraphs: [
          'The bands are labels for ranges of the score, not probabilities: 0–19 is Calm, 20–39 Moderate, 40–59 Elevated, and 60–100 High Panic. A Moderate reading can still include an Extreme Fear market index and a modest bearish Reddit share.',
        ],
      },
      {
        heading: 'What it cannot tell you',
        paragraphs: [
          'A score is only as representative as the posts that were scored. Our own audit found sentiment-scoring bias and small or clustered source samples, so treat source-level accuracy as provisional. Missing inputs are not neutral votes: the breakdown marks unavailable fields. A missing Fear & Greed reading contributes zero of 25 points and is labeled unavailable; when no prior seven-day baseline exists, the relative-shift component falls back to the current mean and is marked as a fallback.',
          'The score does not tell you what price will do next. Extreme fear and subsequent returns need out-of-sample testing before any predictive claim is justified.',
        ],
      },
    ],
    related: ['fear-and-greed', 'reading-crypto-sentiment'],
  },
  {
    slug: 'fear-and-greed',
    title: 'Fear & Greed vs our Panic Score',
    navTitle: 'Fear & Greed vs Panic',
    category: 'Compare indicators',
    readTime: '4 min read',
    updated: '2026-12-17',
    seoTitle: 'Crypto Fear & Greed vs Panic Score: What’s Different? | PanicRadar',
    description:
      'Compare the external crypto Fear & Greed Index with PanicRadar’s Reddit-based Panic Score, why they can disagree, and how to read them without treating either as a forecast.',
    intro:
      'Fear & Greed and the Panic Score both describe crowd fear, but they answer different questions and cover different populations. One is an external market index; the other is a transparent score built from Reddit posts plus that index as one input.',
    takeaways: [
      'Fear & Greed comes from Alternative.me and is not produced by PanicRadar.',
      'The latest Fear & Greed reading contributes up to 25 points to the Panic Score.',
      'Disagreement is normal because the inputs, windows, and scales differ.',
    ],
    sections: [
      {
        heading: 'What the Fear & Greed Index measures',
        paragraphs: [
          'The Crypto Fear & Greed Index is published by Alternative.me on a 0–100 scale. PanicRadar uses these display bands: 0–20 Extreme Fear, 21–40 Fear, 41–60 Neutral, 61–80 Greed, and 81–100 Extreme Greed.',
          'It is a third-party composite reading. Its value here is context: it supplies a market-wide mood snapshot that Reddit posts alone would miss.',
        ],
      },
      {
        heading: 'Why the two numbers can point in different directions',
        paragraphs: [
          'The Panic Score weights five components, not just market fear. A 24-hour Reddit sample can look only moderately bearish while the external index sits in Extreme Fear. Price can also rise over 24 hours after a weak week; that does not make the longer-term mood disappear.',
          'Because Fear & Greed is already inside the Panic Score, they are not independent confirmations. Treat agreement between them as partly built into the formula.',
        ],
      },
      {
        heading: 'Using both without overreading them',
        paragraphs: [
          'Read the units, the time window, and the source first. Then ask which component is doing the work. A sharp move in one input is a reason to inspect the inputs, not a reason to assume the next price move.',
        ],
        bullets: [
          'Check whether each value is a score, a percentage, or a price move.',
          'Check when each value was last updated.',
          'Prefer the component breakdown over a single headline number.',
        ],
      },
    ],
    related: ['panic-score', 'reading-crypto-sentiment'],
  },
  {
    slug: 'reading-crypto-sentiment',
    title: 'How to read any crypto sentiment number',
    navTitle: 'Read sentiment carefully',
    category: 'Data literacy',
    readTime: '6 min read',
    updated: '2026-12-17',
    seoTitle: 'How to Read Crypto Sentiment Data Without Guessing | PanicRadar',
    description:
      'A practical checklist for reading crypto sentiment dashboards: population, time window, scale, sample size, missing data, and the difference between a reading and a forecast.',
    intro:
      'A sentiment number becomes useful when you know what was measured, over what window, and how uncertain it is. This checklist applies to PanicRadar and to any other crypto crowd indicator you encounter.',
    takeaways: [
      'Different time windows and sources can legitimately disagree.',
      'Missing data, a zero score, and a neutral reading are different states.',
      'A historical hit rate is not proof of a repeatable edge without validation.',
    ],
    sections: [
      {
        heading: 'Ask four questions first',
        paragraphs: [
          'Before comparing two indicators, establish what each one is actually measuring. Most confusing disagreements come from mixing populations, windows, or units.',
        ],
        bullets: [
          'Who was measured? Reddit posts, a market-wide index, or a survey are different populations.',
          'What window is covered? A 24-hour score, a seven-day baseline, and a four-hour price change are not interchangeable.',
          'What is the scale? A 0–100 score, a -1 to +1 sentiment value, and a percentage of posts are read differently.',
          'Is the value present? A missing input should be shown as unavailable, not converted to zero or called neutral.',
        ],
      },
      {
        heading: 'Read the dashboard in layers',
        paragraphs: [
          'Start with the current-state cards for the latest available reading and timestamps. Then open the Panic Score breakdown to see which components contributed points. Charts add history and distribution; the live post feed shows examples behind the aggregate.',
          'Our Bull/Bear chart counts posts with literal fear or euphoria phrases, which is narrower than all negative or positive sentiment. Literal phrase detectors have high precision when they fire but low recall; most posts trigger neither. Treat them as activity signals, not psychological measurements.',
        ],
      },
      {
        heading: 'Check the evidence behind source labels',
        paragraphs: [
          'Source accuracy compares historical sentiment direction with later price movement. It is noisy when sample counts are small, and labels can change as more outcomes are recorded. We list sample sizes and flag low samples. Published weights can remain tied while the model gathers or validates evidence; in that case, read the ranking as provisional.',
          'Our public research log documents the audit that changed how these metrics are named and presented. We keep those findings visible because a transparent limitation is more useful than a confident black box.',
        ],
      },
      {
        heading: 'Separate a reading from a forecast',
        paragraphs: [
          'Saying “the crowd is fearful” is a description. Saying “prices will rise because the crowd is fearful” is a forecast and needs its own validation. PanicRadar displays current and historical conditions; it should not be read as investment advice or a guarantee of direction.',
        ],
      },
    ],
    related: ['panic-score', 'fear-and-greed'],
  },
];

// Null-prototype lookup prevents inherited keys such as "constructor" from
// resolving as guide pages for unknown /learn/:slug routes.
export const learnPageMap = Object.assign(
  Object.create(null),
  Object.fromEntries(learnPages.map((page) => [page.slug, page])),
);
