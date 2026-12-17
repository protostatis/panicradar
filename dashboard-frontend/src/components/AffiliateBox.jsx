const CATEGORY_LABELS = {
  exchange: 'Exchange',
  wallet: 'Custody',
  tools: 'Analytics',
  tax: 'Tax',
};

const AffiliateBox = ({ recommendations }) => {
  if (!recommendations?.length) return null;

  return (
    <div>
      <div className="grid gap-px overflow-hidden rounded-2xl border border-slate-800/80 bg-slate-800/70 sm:grid-cols-2">
        {recommendations.map((affiliate) => (
          <a
            key={affiliate.name}
            href={affiliate.url}
            target="_blank"
            rel="noopener noreferrer"
            className="group flex flex-col bg-[var(--radar-surface-0)] p-4 transition-colors hover:bg-slate-900/70"
          >
            <div className="flex items-center justify-between gap-3">
              <span className="text-[0.68rem] font-medium uppercase tracking-[0.14em] text-slate-400">
                {CATEGORY_LABELS[affiliate.category] || 'Partner'}
              </span>
              <span aria-hidden="true" className="text-xs text-slate-400 transition-colors group-hover:text-cyan-300">↗</span>
            </div>
            <div className="mt-2 text-sm font-medium text-slate-100">{affiliate.name}</div>
            <div className="mt-1 text-sm leading-relaxed text-slate-400">{affiliate.description}</div>
          </a>
        ))}
      </div>
      <p className="mt-3 text-xs text-slate-400">
        Partner links. We may earn a commission at no extra cost to you.
      </p>
    </div>
  );
};

export default AffiliateBox;
