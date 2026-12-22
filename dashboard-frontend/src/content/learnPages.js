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
    updated: '2026-12-21',
    seoTitle: 'Crypto Panic Score Explained: The 5 Inputs | PanicRadar',
    description:
      'See how PanicRadar’s 0–100 crypto Panic Score is calculated from market-discussion Reddit sentiment and market fear, how it is calibrated, and what it cannot tell you.',
    intro:
      'The Panic Score is a 0–100 reading of fear in a specific slice of crypto discussion: scored market-discussion Reddit posts from the last 24 hours, placed next to recent market fear. Exchange-support, wallet-help, scam-report, and tax subreddits are excluded so account complaints do not masquerade as market panic. It describes current conditions, not what prices will do next.',
    takeaways: [
      'The score is built from five additive inputs and caps at 100.',
      'Fear & Greed can supply up to 25 of the 100 points, so the two readings are not independent.',
      'Crowd activity helps separate acute panic (elevated stress with active posting) from quiet fear or bear-market apathy.',
    ],
    sections: [
      {
        heading: 'What goes into the 24-hour score',
        paragraphs: [
          'Each request to the panic-score endpoint reads recent Reddit posts from market-discussion subreddits with a valid sentiment score. Exchange-support, scam-report, wallet-help, tax, beginner Q&A, meta, and mining subreddits are filtered out. The current 24 hours are compared with a rolling 60-day baseline of the same scoring model, and market fear is read from the latest Fear & Greed observation.',
        ],
        bullets: [
          'Bearish post share — up to 25 points: share of market Reddit posts below the active model’s bearish threshold (−0.25 under TypeSafe Jev, −0.05 under Qwen3-Embedding-8B, −0.10 under legacy MiniLM).',
          'Shift vs 60-day baseline — up to 25 points: how many standard deviations below the 60-day daily mean today sits (2.5σ reaches the cap).',
          'Negative post intensity — up to 20 points: severity of negative-scoring posts, scaled to the active model’s observed range (−0.15 floor to −0.80 cap under TypeSafe Jev; −0.045 to −0.145 under Qwen3-Embedding-8B).',
          'Market fear context — up to 25 points: lower Fear & Greed readings contribute more points.',
          'Explicit fear language — up to 5 points: posts with explicit fear/capitulation signals (model fear probabilities under TypeSafe Jev or fear-phrase triggers under embedding models).',
        ],
      },
      {
        heading: 'How the live breakdown shows the split',
        paragraphs: [
          'The live breakdown sorts inputs by the points they contribute and separates external market fear from the filtered Reddit sample. A market-led score can therefore sit beside few or zero bearish Reddit posts: the shares describe where awarded points came from, not independent confirmation.',
          'Negative post intensity averages every market post below zero, while the bearish share counts only posts below the bearish threshold. When a 60-day baseline has at least seven days of history, the dashboard also reports crowd activity as today’s 24-hour post count divided by the 60-day daily median.',
        ],
      },
      {
        heading: 'How to read the bands and crowd regimes',
        paragraphs: [
          'The score bands are descriptive ranges, not probabilities: 0–19 is Calm, 20–39 Moderate, 40–59 Elevated, and 60–100 High Panic. Alongside the score, crowd regime labels distinguish Acute Panic (score 60+) from Quiet Fear / Apathy (Fear & Greed at or below 25 while posting activity sits at or below 0.65× the 60-day median) and Market Fear, Calm Crowd.',
        ],
      },
      {
        heading: 'What it cannot tell you',
        paragraphs: [
          'A score is only as representative as the posts that were scored. Our own audit found sentiment-scoring bias and small or clustered source samples, so treat source-level accuracy as provisional and watch for the thin-sample notice when fewer than 20 market posts appear in the 24-hour window. Missing inputs are not neutral votes: a missing Fear & Greed reading contributes zero of 25 points and is labeled unavailable; when no prior baseline exists, the relative-shift component falls back to the current mean and is marked as a fallback.',
          'The score does not tell you what price will do next. Our paired 5-month causal study (9,468 market-subreddit posts) found that BTC hourly returns Granger-cause crowd sentiment within ~2 hours (FDR q = 0.002), while sentiment-to-price effects did not survive multiple-testing correction or out-of-sample walk-forward tests.',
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
