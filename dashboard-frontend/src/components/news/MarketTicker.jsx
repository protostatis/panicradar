const TickerItem = ({ label, value, isPositive, isNegative }) => (
  <span className="inline-flex min-w-[8.5rem] flex-1 basis-36 items-center justify-between gap-2 whitespace-nowrap rounded-full border border-slate-700/70 bg-slate-950/80 px-3 py-1.5 sm:justify-center">
    <span className="text-[0.65rem] font-semibold uppercase tracking-[0.18em] text-slate-500">{label}</span>
    <span
      className={
        isPositive ? 'text-green-400' : isNegative ? 'text-red-400' : 'text-slate-200'
      }
    >
      {value}
    </span>
  </span>
);

const MarketTicker = ({ context }) => {
  if (!context) return null;

  const items = [
    context.btc_price && {
      label: 'BTC',
      value: context.btc_price,
      isPositive: context.btc_price_direction === 'up',
      isNegative: context.btc_price_direction === 'down',
    },
    context.eth_price && { label: 'ETH', value: context.eth_price },
    context.sol_price && { label: 'SOL', value: context.sol_price },
    context.xrp_price && { label: 'XRP', value: context.xrp_price },
    context.hype_price && { label: 'HYPE', value: context.hype_price },
    context.total_market_cap && { label: 'MCAP', value: context.total_market_cap },
    context.market_cap && {
      label: 'MCAP',
      value: context.market_cap,
      isPositive: context.market_cap_change?.startsWith('+'),
      isNegative: context.market_cap_change?.startsWith('-'),
    },
    context.volume_24h && { label: 'VOL 24H', value: context.volume_24h },
    context.btc_dominance && { label: 'BTC.D', value: context.btc_dominance },
    context.eth_dominance && { label: 'ETH.D', value: context.eth_dominance },
    context.liquidations_24h && {
      label: 'LIQ',
      value: context.liquidations_24h,
      isNegative: true,
    },
    context.total_tvl && { label: 'TVL', value: context.total_tvl },
    context.stablecoins_mcap && { label: 'STABLES', value: context.stablecoins_mcap },
  ].filter(Boolean);

  if (items.length === 0) return null;

  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-950/80 p-2 shadow-lg shadow-slate-950/30">
      <div
        className="flex flex-wrap items-center gap-2 font-mono text-xs"
        role="group"
        aria-label="Daily market snapshot prices"
      >
        <span
          className="inline-flex shrink-0 items-center rounded-full border border-emerald-400/20 bg-slate-950 px-3 py-1.5 text-[0.65rem] font-semibold uppercase tracking-[0.18em] text-cyan-300"
          title="Snapshot captured by the daily scan, separate from the live dashboard feed"
        >
          Daily snapshot
        </span>
        {items.map((item, i) => (
          <TickerItem key={`${item.label}-${i}`} {...item} />
        ))}
      </div>
    </div>
  );
};

export default MarketTicker;
