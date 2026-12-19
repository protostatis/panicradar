import { Link } from 'react-router-dom';
import useRouteSEO from '../hooks/useRouteSEO';
import { trackEvent, GA_EVENTS } from '../utils/analytics';

const blogPosts = [
  {
    slug: 'adaptive-core-research',
    title: 'Inside Adaptive Core: A Cash Cushion for Drawdowns and Peaks',
    date: '2026-12-19',
    excerpt: 'Adaptive Core is not a market-timing oracle. It is a weekly GA-LSTM allocator with a structural cash sleeve — here is how it trades some upside for smaller drawdowns while still participating in crypto’s strongest years.',
    category: 'Research',
    readingTime: '8 min',
  },
  {
    slug: 'introducing-model-portfolio',
    title: 'Introducing PanicRadar’s Model Portfolio',
    date: '2026-12-18',
    excerpt: 'In our June 2022 replay, one model raised its cash target to 57.9%. Did it get there before the sell-off? Step back one week, then take a first look at the weekly paper portfolio we’re building.',
    category: 'Announcement',
    readingTime: '2 min',
  },
  {
    slug: 'measuring-ourselves',
    title: 'The Day We Realized Our Sentiment Engine Was Measuring Itself',
    date: '2026-07-23',
    excerpt: 'After 29,000 crawls and 7 months of data, we audited our own AI pipeline. Most sources converged to coin-flip accuracy. Our "fear index" was mostly regex. And our Thompson Sampling was optimizing something we didn\'t intend. Here\'s what we got wrong — and why it matters.',
    category: 'Research',
    readingTime: '14 min',
  },
  {
    slug: 'gp-beta-correlated-sampling',
    title: 'Teaching Our Crawler That r/Bitcoin and r/CryptoCurrency Are Related',
    date: '2026-02-07',
    excerpt: 'We built a Gaussian Process model that lets our Bayesian crawler share knowledge between similar Reddit sources. When r/bitcoin proves accurate, r/cryptocurrency\'s beliefs improve too. Here\'s the math behind correlated Thompson Sampling.',
    category: 'Research',
    readingTime: '12 min',
  },
  {
    slug: 'looking-for-partners',
    title: 'Looking for Affiliate Partners',
    date: '2026-02-04',
    excerpt: 'PanicRadar.ai is seeking affiliate partners to help grow our crypto sentiment intelligence platform. Learn about our partnership program and how you can earn commissions.',
    category: 'Announcement',
    readingTime: '3 min',
  },
  {
    slug: 'causal-analysis-findings',
    title: 'What We Learned: Does Reddit Sentiment Actually Move Crypto Prices?',
    date: '2026-02-04',
    excerpt: 'We ran a rigorous causal analysis to find out if social media sentiment predicts crypto price movements. The answer surprised us — price leads sentiment by ~15 hours, not the other way around.',
    category: 'Research',
    readingTime: '8 min',
  },
];

const Blog = () => {
  useRouteSEO('/blog');
  const researchPosts = blogPosts.filter((post) => post.category !== 'Announcement');
  const announcements = blogPosts.filter((post) => post.category === 'Announcement');

  return (
    <div className="space-y-8">
      <header className="radar-panel radar-panel--accent p-6 sm:p-8">
        <div className="radar-kicker radar-kicker--tick mb-3">Research Log</div>
        <h1 className="font-display max-w-3xl text-3xl font-semibold tracking-tight text-slate-100 sm:text-4xl">
          Crypto Sentiment Research &amp; Insights
        </h1>
        <p className="mt-3 max-w-3xl text-slate-400 leading-relaxed">
          Data-driven research on crypto market sentiment, Bayesian source
          analysis, and contrarian signal detection. We publish what we learn
          building PanicRadar — including what doesn&apos;t work.
        </p>
      </header>

      <div className="grid gap-6 md:grid-cols-3">
        {researchPosts.map((post) => (
          <article key={post.slug} className="h-full">
            <Link
              to={`/blog/${post.slug}`}
              onClick={() => trackEvent(GA_EVENTS.BLOG_ARTICLE_CLICK, { label: post.slug, title: post.title })}
              className="radar-panel flex h-full flex-col p-6 transition-all hover:-translate-y-0.5 hover:border-cyan-400/40"
            >
              <div className="mb-3 flex flex-wrap items-center gap-3">
                <span className="radar-chip px-2 py-1 text-xs font-medium text-cyan-300">
                  {post.category}
                </span>
                <time dateTime={post.date} className="text-sm text-slate-500">
                  {post.date}
                </time>
                <span className="text-sm text-slate-500">
                  {post.readingTime} read
                </span>
              </div>
              <h2 className="mb-2 text-xl font-semibold text-slate-100 leading-snug">
                {post.title}
              </h2>
              <p className="text-slate-400 leading-relaxed">{post.excerpt}</p>
              <span className="mt-auto border-t border-slate-800/70 pt-4 text-cyan-300 text-sm font-medium">
                Read more &rarr;
              </span>
            </Link>
          </article>
        ))}
      </div>

      {announcements.length > 0 && (
        <section aria-labelledby="announcements-title" className="space-y-3">
          <h2 id="announcements-title" className="text-xs font-semibold uppercase tracking-[0.18em] text-slate-500">
            Announcements
          </h2>
          {announcements.map((post) => (
            <article key={post.slug}>
              <Link
                reloadDocument
                to={`/blog/${post.slug}`}
                onClick={() => trackEvent(GA_EVENTS.BLOG_ARTICLE_CLICK, { label: post.slug, title: post.title })}
                className="radar-panel flex flex-col gap-3 p-5 transition-all hover:border-cyan-400/40 sm:flex-row sm:items-center sm:justify-between sm:p-6"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-3">
                    <span className="radar-chip px-2 py-1 text-xs font-medium text-slate-300">
                      {post.category}
                    </span>
                    <time dateTime={post.date} className="text-sm text-slate-500">
                      {post.date}
                    </time>
                    <span className="text-sm text-slate-500">{post.readingTime} read</span>
                  </div>
                  <h3 className="mt-2 text-lg font-semibold text-slate-100">{post.title}</h3>
                  <p className="mt-1 max-w-3xl text-sm leading-relaxed text-slate-400">{post.excerpt}</p>
                </div>
                <span className="radar-link shrink-0 text-sm font-medium text-cyan-300">
                  Read more &rarr;
                </span>
              </Link>
            </article>
          ))}
        </section>
      )}
    </div>
  );
};

export default Blog;
