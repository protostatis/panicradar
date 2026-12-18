import SectionHeader from '../ui/SectionHeader';
import { EmptyState } from '../ui/StateViews';

const DefiSignalsSection = ({ signals }) => {
  if (!signals || signals.length === 0) {
    return (
      <section id="defi" className="scroll-mt-32">
        <SectionHeader kicker="On-chain" title="DeFi Signals" />
        <div className="mt-4">
          <EmptyState
            icon={'\u29BF'}
            title="No DeFi signals today"
            message="On-chain DeFi signals appear here when the daily scan surfaces them."
          />
        </div>
      </section>
    );
  }

  return (
    <section id="defi" className="scroll-mt-32">
      <SectionHeader
        kicker="On-chain"
        title="DeFi Signals"
        description="Lending, liquidity, and leverage shifts from on-chain data."
      />
      <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
        {signals.map((signal, i) => (
          <div
            key={i}
            className="rounded-xl border border-slate-800/70 bg-slate-950/35 p-5 transition-colors hover:border-cyan-400/40"
          >
            <h3 className="mb-2 text-base font-semibold leading-snug text-slate-100">
              {signal.headline}
            </h3>
            <p className="mb-2 max-w-[70ch] text-sm leading-relaxed text-slate-400">
              {signal.why_interesting}
            </p>
            <span className="font-mono text-xs text-slate-600">{signal.source}</span>
          </div>
        ))}
      </div>
    </section>
  );
};

export default DefiSignalsSection;
