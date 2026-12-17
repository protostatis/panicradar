import { Link } from 'react-router-dom';
import { learnPages } from '../../content/learnPages';
import SectionHeader from '../ui/SectionHeader';

const GuideGrid = () => (
  <section className="space-y-7">
    <SectionHeader
      kicker="Learn in a few minutes"
      kickerTick
      title="Understand one number at a time"
      description="Start with the question you are asking. Each guide explains the inputs, the limits, and how to read the live dashboard without turning a reading into a forecast."
      className="[&_h2]:scroll-mt-28"
    />
    <div className="grid gap-5 md:grid-cols-3">
      {learnPages.map((page, index) => (
        <Link
          key={page.slug}
          to={`/learn/${page.slug}`}
          className="radar-panel group flex h-full flex-col p-6 transition-all hover:-translate-y-0.5 hover:border-cyan-400/45"
        >
          <div className="flex items-center justify-between gap-3">
            <span className="text-xs font-semibold uppercase tracking-[0.18em] text-cyan-300">
              {page.category}
            </span>
            <span className="font-mono text-xs text-slate-600">0{index + 1}</span>
          </div>
          <h3 className="font-display mt-4 text-xl font-semibold leading-snug text-slate-100">
            {page.title}
          </h3>
          <p className="mt-3 flex-1 text-sm leading-relaxed text-slate-400">{page.description}</p>
          <div className="mt-5 flex items-center justify-between border-t border-slate-800 pt-4 text-xs text-slate-500">
            <span>{page.readTime}</span>
            <span className="font-medium text-cyan-300 transition-transform group-hover:translate-x-0.5">
              Read guide →
            </span>
          </div>
        </Link>
      ))}
    </div>
  </section>
);

export default GuideGrid;
