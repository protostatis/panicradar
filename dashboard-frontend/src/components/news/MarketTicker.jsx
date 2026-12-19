const TickerItem = ({ label, value, suffix, isPositive, isNegative }) => (
  <span className="inline-flex min-w-0 items-center justify-between gap-2 whitespace-nowrap rounded-full border border-slate-700/70 bg-slate-950/80 px-3 py-1.5 sm:justify-center">
    <span className="text-[0.65rem] font-semibold uppercase tracking-[0.18em] text-slate-500">{label}</span>
    <span
      className={`block min-w-0 truncate ${
        isPositive ? 'text-green-400' : isNegative ? 'text-red-400' : 'text-slate-200'
      }`}
    >
      {value}
      {suffix ? <span className="ml-1 text-[0.65rem] opacity-85">{suffix}</span> : null}
    </span>
  </span>
);

const MarketTicker = ({ context }) => {
  if (!context) return null;

  const btcDir = context.btc_price_direction;
  const mcapChange = context.market_cap_change;
  const items = [
    context.btc_price && {
      label: 'BTC',
      value: context.btc_price,
      suffix: btcDir === 'up' ? '▲' : btcDir === 'down' ? '▼' : '',
      isPositive: btcDir === 'up',
      isNegative: btcDir === 'down',
    },
    context.eth_price && { label: 'ETH', value: context.eth_price },
    context.sol_price && { label: 'SOL', value: context.sol_price },
    context.xrp_price && { label: 'XRP', value: context.xrp_price },
    context.hype_price && { label: 'HYPE', value: context.hype_price },
    context.total_market_cap && { label: 'MCAP', value: context.total_market_cap },
    context.market_cap && {
      label: 'MCAP',
      value: context.market_cap,
      suffix: mcapChange || '',
      isPositive: mcapChange?.startsWith('+'),
      isNegative: mcapChange?.startsWith('-'),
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
        className="flex flex-col gap-2 font-mono text-xs sm:flex-row sm:flex-wrap sm:items-center"
        role="group"
        aria-label="Daily market snapshot prices"
      >
        <span
          className="inline-flex w-fit shrink-0 items-center rounded-full border border-emerald-400/20 bg-slate-950 px-3 py-1.5 text-[0.65rem] font-semibold uppercase tracking-[0.18em] text-cyan-300"
          title="Snapshot captured by the daily scan, separate from the live dashboard feed"
        >
          Daily snapshot
        </span>
        <div
          className="grid grid-cols-2 gap-2 sm:grid sm:min-w-0 sm:flex-1 sm:grid-cols-[repeat(auto-fit,minmax(8rem,1fr))]"
          role="group"
          aria-label="Market snapshot metrics"
        >
          {items.map((item, i) => (
            <TickerItem key={`${item.label}-${i}`} {...item} />
          ))}
        </div>
      </div>
    </div>
  );
};

export default MarketTicker;
