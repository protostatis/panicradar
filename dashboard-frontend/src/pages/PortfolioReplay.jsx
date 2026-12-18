import { Link, useLocation } from 'react-router-dom';
import useSEO from '../hooks/useSEO';

/**
 * Full-bleed wrapper around the self-contained research replay.
 * The replay is a static HTML artifact served from /public/replay/index.html.
 * It compares Adaptive Core (CPM GA/LSTM) and Macro Allocator against fixed
 * benchmarks; it is a research/backtest page, not the PanicRadar
 * panic-conditioned rules model shown on /portfolio.
 */
const PortfolioReplay = () => {
  const location = useLocation();
  const requested = new URLSearchParams(location.search);
  const iframeParams = new URLSearchParams({ noguide: '1' });
  if (['ai', 'ch'].includes(requested.get('policy'))) {
    iframeParams.set('policy', requested.get('policy'));
  }
  if (['mom', 'btc', 'eth'].includes(requested.get('show'))) {
    iframeParams.set('show', requested.get('show'));
  }
  const replaySrc = `/replay/index.html?${iframeParams.toString()}`;

  useSEO({
    title: 'Weekly Portfolio Replay (Research Preview)',
    description:
      'Embedded walk-forward research replay from crypto_portfolio_manager: 552 weekly allocations across BTC, ETH, and USD versus benchmarks. Backtest research only — not the PanicRadar sentiment model and not investment advice.',
    url: 'https://panicradar.ai/portfolio/replay',
    noindex: true,
  });

  return (
    <div className="flex h-screen flex-col bg-[#08101d] text-slate-100">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-[#1e2e49] bg-[#0b1526] px-3 py-2 text-xs sm:px-4 md:h-9 md:flex-nowrap md:py-0">
        <Link
          to="/portfolio"
          className="inline-flex shrink-0 items-center gap-1.5 font-medium text-slate-300 transition-colors hover:text-cyan-300"
        >
          ← Model Portfolio
        </Link>
        <span className="hidden min-w-0 truncate text-slate-500 md:inline">
          Research backtest only — not live signals or investment advice · Adaptive Core + Macro
          Allocator (separate from the PanicRadar rules model)
        </span>
        <a
          href="/replay/algorithms.html"
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex shrink-0 items-center gap-1 text-slate-400 transition-colors hover:text-cyan-300"
        >
          Algorithm paper ↗
        </a>
        <a
          href={replaySrc}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex shrink-0 items-center gap-1 text-slate-400 transition-colors hover:text-cyan-300"
        >
          Full screen ↗
        </a>
        <span className="w-full text-center text-slate-500 md:hidden">
          Research backtest only — not live signals or investment advice.
        </span>
      </div>
      <div className="min-h-0 flex-1">
        <iframe
          title="Crypto Portfolio Replay — weekly walk-forward research replay"
          src={replaySrc}
          className="h-full w-full border-0"
        />
      </div>
    </div>
  );
};

export default PortfolioReplay;
