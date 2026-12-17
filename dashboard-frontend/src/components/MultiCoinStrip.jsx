import { useState, useEffect } from 'react';
import { fetchCoinsList, fetchCoinPrice, fetchCoinHistory } from '../api/client';
import Delta from './ui/Delta';
import { formatPrice } from '../utils/format';

const MAX_COINS = 10;
const MIN_COINS = 6;
const SPARK_DAYS = 14;
const FALLBACK_COINS = ['BTC', 'ETH', 'SOL', 'BNB', 'XRP', 'ADA'];

const Sparkline = ({ points }) => {
  if (!points || points.length < 2) {
    return <div className="h-8" aria-hidden="true" />;
  }
  const w = 120;
  const h = 32;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const range = max - min || 1;
  const step = w / (points.length - 1);
  const coords = points.map((point, index) => {
    const x = index * step;
    const y = h - ((point - min) / range) * (h - 6) - 3;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const rising = points[points.length - 1] >= points[0];
  const stroke = rising ? '#34d399' : '#fb7185';
  const fill = rising ? 'rgba(52, 211, 153, 0.10)' : 'rgba(251, 113, 133, 0.10)';
  const area = `0,${h} ${coords.join(' ')} ${w},${h}`;

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-8 w-full" preserveAspectRatio="none" aria-hidden="true">
      <polygon points={area} fill={fill} />
      <polyline
        points={coords.join(' ')}
        fill="none"
        stroke={stroke}
        strokeWidth="1.5"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  );
};

const CoinCell = ({ coin }) => (
  <div className="flex min-w-0 flex-col bg-[#07111f] p-4">
    <div className="flex items-baseline justify-between gap-2">
      <span className="font-display text-sm font-semibold tracking-wide text-slate-300">{coin.symbol}</span>
      {typeof coin.change24h === 'number' ? (
        <Delta value={coin.change24h} suffix="%" className="text-xs" />
      ) : (
        <span className="text-xs text-slate-600">—</span>
      )}
    </div>
    <div className="radar-tabular mt-1.5 text-base font-semibold text-slate-50">
      {formatPrice(coin.price) ?? '—'}
    </div>
    <div className="mt-3">
      {coin.spark?.length > 1 ? (
        <Sparkline points={coin.spark} />
      ) : (
        <div className="flex h-8 items-center text-[0.65rem] text-slate-600">No 14-day data</div>
      )}
    </div>
  </div>
);

const MultiCoinStrip = () => {
  const [coins, setCoins] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const list = await fetchCoinsList();
        const symbols = (list?.coins?.length ? list.coins : []).slice(0, MAX_COINS);
        const seen = new Set(symbols);
        for (const fallback of FALLBACK_COINS) {
          if (symbols.length >= MIN_COINS) break;
          if (!seen.has(fallback)) {
            symbols.push(fallback);
            seen.add(fallback);
          }
        }

        const results = await Promise.all(
          symbols.map(async (symbol) => {
            try {
              const [price, history] = await Promise.all([
                fetchCoinPrice(symbol),
                fetchCoinHistory(symbol, SPARK_DAYS),
              ]);
              return {
                symbol,
                price: price?.price,
                change24h: price?.change_24h,
                spark:
                  (history?.data || [])
                    .slice(-SPARK_DAYS)
                    .map((day) => day.price)
                    .filter(Number.isFinite) || [],
              };
            } catch {
              return { symbol, spark: [] };
            }
          }),
        );

        if (!cancelled) {
          setCoins(results);
          setLoading(false);
        }
      } catch {
        if (!cancelled) setLoading(false);
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) {
    return (
      <div className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-slate-800/80 bg-slate-800/70 sm:grid-cols-3 lg:grid-cols-6">
        {Array.from({ length: MIN_COINS }).map((_, index) => (
          <div key={index} className="h-[124px] animate-pulse bg-[#07111f]" />
        ))}
      </div>
    );
  }

  if (coins.length === 0) return null;

  const desktopColumns = coins.length >= 6 ? 'lg:grid-cols-6' : 'lg:grid-cols-3';

  return (
    <div>
      <div className="mb-2.5 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-0.5">
        <h3 className="text-xs font-medium text-slate-500">Other tracked markets</h3>
        <span className="text-[0.68rem] text-slate-600">24h change · sparklines track 14 days</span>
      </div>
      <div className={`grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-slate-800/80 bg-slate-800/70 sm:grid-cols-3 ${desktopColumns}`}>
        {coins.slice(0, 12).map((coin) => (
          <CoinCell key={coin.symbol} coin={coin} />
        ))}
      </div>
    </div>
  );
};

export default MultiCoinStrip;
