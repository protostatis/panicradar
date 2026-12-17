import { Link } from 'react-router-dom';
import { trackEvent, GA_EVENTS } from '../../utils/analytics';
import SectionHeader from '../ui/SectionHeader';
import Panel from '../ui/Panel';

const PRINCIPLES = [
  {
    number: '01',
    title: 'Describe the present',
    text: 'The dashboard reports what the inputs say now and how they changed. It does not claim to know the next price move.',
  },
  {
    number: '02',
    title: 'Show the inputs',
    text: 'The Panic Score exposes its five components and their point caps. If a component cannot be calculated, its status is marked instead of quietly becoming a neutral vote.',
  },
  {
    number: '03',
    title: 'Keep the uncertainty visible',
    text: 'Source accuracy comes with sample counts. When published weights are tied or a source has little evidence, the interface says so.',
  },
];

const MethodPrinciples = () => (
  <section className="space-y-7">
    <SectionHeader
      kicker="How we present the data"
      kickerTick
      title="Clear about what the numbers can—and can’t—tell you"
      description="A useful market dashboard should make its assumptions inspectable. These are the presentation rules behind every reading on PanicRadar."
    />
    <div className="grid gap-5 md:grid-cols-3">
      {PRINCIPLES.map((item) => (
        <div key={item.number} className="radar-card p-6">
          <div className="font-mono text-xs text-cyan-300">{item.number}</div>
          <h3 className="font-display mt-4 text-xl font-semibold text-slate-100">{item.title}</h3>
          <p className="mt-2 text-sm leading-relaxed text-slate-400">{item.text}</p>
        </div>
      ))}
    </div>
    <Panel accent pad="lg">
      <div className="grid gap-6 lg:grid-cols-[1fr_auto] lg:items-center">
        <div>
          <div className="text-xs font-semibold uppercase tracking-[0.2em] text-cyan-300">
            Read the audit
          </div>
          <h3 className="font-display mt-2 text-2xl font-semibold text-slate-50">
            We published the time our sentiment engine was measuring itself.
          </h3>
          <p className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-400">
            After 29,000 crawls, most sources converged toward coin-flip accuracy and several labels overstated what they measured. The research log explains what changed and what remains under evaluation.
          </p>
        </div>
        <Link
          to="/blog/measuring-ourselves"
          onClick={() => trackEvent(GA_EVENTS.BLOG_ARTICLE_CLICK, { label: 'landing_audit' })}
          className="radar-button-ghost whitespace-nowrap px-5 py-3 text-sm"
        >
          Read the audit →
        </Link>
      </div>
    </Panel>
  </section>
);

export default MethodPrinciples;
