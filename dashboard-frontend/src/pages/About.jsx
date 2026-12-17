import { Link } from 'react-router-dom';
import useRouteSEO from '../hooks/useRouteSEO';

const About = () => {
  useRouteSEO('/about');

  return (
    <div className="mx-auto max-w-5xl space-y-8">
      <header className="radar-panel radar-panel--accent p-6 sm:p-8 lg:p-10">
        <div className="radar-kicker radar-kicker--tick">Methodology &amp; limits</div>
        <h1 className="font-display mt-3 max-w-3xl text-3xl font-semibold tracking-tight text-slate-50 sm:text-4xl">
          What PanicRadar measures—and what it does not claim
        </h1>
        <p className="mt-4 max-w-3xl text-base leading-relaxed text-slate-400">
          PanicRadar is a live explainer for crypto crowd conditions. It brings Reddit sentiment, an external Fear &amp; Greed index, price volatility, and a sourced daily briefing into one place—then shows the inputs, timestamps, and limits behind each number.
        </p>
      </header>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="radar-panel p-6 sm:p-8">
          <h2 className="font-display text-xl font-semibold text-slate-100">Core inputs</h2>
          <ul className="mt-4 space-y-3 text-sm leading-relaxed text-slate-400">
            <li><strong className="text-slate-200">Scored Reddit posts.</strong> A 24-hour sample feeds the Panic Score and the post feed. Scored posts are not a representative poll of all crypto participants.</li>
            <li><strong className="text-slate-200">Crypto Fear &amp; Greed.</strong> An external index from Alternative.me, shown as its own reading and also used as up to 25 points of the Panic Score.</li>
            <li><strong className="text-slate-200">Price and realized volatility.</strong> BTC and selected coin prices with 24h and 7d changes. High volatility describes the size of recent moves, not direction.</li>
            <li><strong className="text-slate-200">Daily briefing.</strong> Selected news signals with links to their original sources and concise context. The briefing is separate from the Reddit Panic Score.</li>
          </ul>
        </section>

        <section className="radar-panel p-6 sm:p-8">
          <h2 className="font-display text-xl font-semibold text-slate-100">How the Panic Score is calculated</h2>
          <p className="mt-3 text-sm leading-relaxed text-slate-400">
            The 0–100 score adds five capped components from the same calculation and returns that breakdown with the headline number:
          </p>
          <ol className="mt-4 space-y-2 text-sm text-slate-300">
            <li><span className="font-mono text-cyan-300">0–25</span> Bearish share of scored Reddit posts (below -0.10).</li>
            <li><span className="font-mono text-cyan-300">0–25</span> Negative shift versus the prior seven-day baseline.</li>
            <li><span className="font-mono text-cyan-300">0–20</span> Intensity of negative post scores.</li>
            <li><span className="font-mono text-cyan-300">0–25</span> Market fear context from the latest Fear &amp; Greed reading.</li>
            <li><span className="font-mono text-cyan-300">0–5</span> Share of posts with literal fear-language triggers.</li>
          </ol>
          <Link to="/learn/panic-score" className="mt-4 inline-block text-sm font-medium text-cyan-300 hover:text-cyan-200">
            Read the full guide with the live breakdown →
          </Link>
        </section>

        <section className="radar-panel p-6 sm:p-8">
          <h2 className="font-display text-xl font-semibold text-slate-100">Source evidence and Bayesian beliefs</h2>
          <p className="mt-3 text-sm leading-relaxed text-slate-400">
            Each source has a Beta distribution over recorded outcome accuracy. Belief means and historical alignment labels are shown with sample counts. They are observational summaries of past data, not proof of a repeatable edge.
          </p>
          <p className="mt-3 text-sm leading-relaxed text-slate-400">
            In our July 2026 audit, most sources clustered near 50% accuracy and some early labels were overconfident. We now flag small samples and tied weights. When published weights are equal, source weighting is provisional rather than a learned ranking.
          </p>
          <div className="mt-4 flex flex-wrap gap-x-4 gap-y-2 text-sm">
            <Link to="/sources" className="font-medium text-cyan-300 hover:text-cyan-200">Inspect source evidence →</Link>
            <Link to="/blog/measuring-ourselves" className="font-medium text-slate-400 hover:text-slate-200">Read the audit</Link>
          </div>
        </section>

        <section className="radar-panel p-6 sm:p-8">
          <h2 className="font-display text-xl font-semibold text-slate-100">Known limits and editorial rules</h2>
          <ul className="mt-4 space-y-2.5 text-sm leading-relaxed text-slate-400">
            <li>A reading of fear or greed is a description, not a price forecast.</li>
            <li>Fear &amp; Greed is already inside the Panic Score, so the two are not independent confirmations.</li>
            <li>Missing data and stale timestamps are shown as unavailable rather than being treated as calm or zero.</li>
            <li>Briefing stories link to their original sources. We publish aggregate scores, not private user profiles or screenshots of individuals&apos; posts.</li>
            <li>Partner links on the dashboard are labeled and separated from editorial data. They do not change scores or rankings.</li>
          </ul>
        </section>
      </div>

      <section className="radar-panel p-6 sm:p-8">
        <h2 className="font-display text-xl font-semibold text-slate-100">Disclaimer</h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-400">
          PanicRadar is informational only and does not constitute financial, investment, legal, or tax advice. Cryptocurrency markets carry significant risk. Do your own research and never invest more than you can afford to lose.
        </p>
        <div className="mt-5 flex flex-wrap gap-3">
          <Link to="/learn/reading-crypto-sentiment" className="radar-button-primary px-5 py-2.5 text-sm">How to read the data</Link>
          <Link to="/dashboard" className="radar-button-ghost px-5 py-2.5 text-sm">Open live dashboard</Link>
        </div>
      </section>
    </div>
  );
};

export default About;
