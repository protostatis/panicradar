import { useState, useEffect } from 'react';
import { fetchCoinsList, fetchCoinPrice, fetchCoinHistory } from '../api/client';
import Delta from './ui/Delta';
import { formatPrice } from '../utils/format';
import { fillCalendarWindow } from '../utils/chartWindows';

const MAX_COINS = 10;
const MIN_COINS = 6;
const SPARK_DAYS = 14;
// Includes enough extra calendar days to cover today's partial bucket and any
// cutoff boundary returned by the daily history endpoint.
const SPARK_FETCH_DAYS = 20;
const FALLBACK_COINS = ['BTC', 'ETH', 'SOL', 'BNB', 'XRP', 'ADA'];

const sparkTrend = (points) => {
  const values = (points || []).filter((value) => typeof value === 'number' && Number.isFinite(value));
  if (values.length < 2) return { text: 'insufficient observations', stroke: '#94a3b8' };
  const first = values[0];
  const last = values[values.length - 1];
  if (last > first) return { text: 'higher over the window', stroke: '#34d399' };
  if (last < first) return { text: 'lower over the window', stroke: '#fb7185' };
  return { text: 'flat over the window', stroke: '#94a3b8' };
};

/**
 * Inline sparkline over a calendar-aligned series. `null` entries break the
 * path so missing dates stay visible as gaps instead of bridging across them.
 */
const Sparkline = ({ points }) => {
  const finite = (points || [])
    .map((value, index) =>
      typeof value === 'number' && Number.isFinite(value) ? { index, value } : null,
    )
    .filter(Boolean);
  if (finite.length === 0 || points.length < 2) {
    return <div className="h-8" aria-hidden="true" />;
  }

  const w = 120;
  const h = 32;
  const min = Math.min(...finite.map((point) => point.value));
  const max = Math.max(...finite.map((point) => point.value));
  const range = max - min || 1;
  const x = (index) => (index / (points.length - 1)) * w;
  const y = (value) => h - ((value - min) / range) * (h - 6) - 3;
  const stroke = sparkTrend(points).stroke;

  const segments = [];
  let current = [];
  points.forEach((value, index) => {
    if (typeof value === 'number' && Number.isFinite(value)) {
      current.push({ x: x(index), y: y(value) });
    } else if (current.length > 0) {
      segments.push(current);
      current = [];
    }
  });
  if (current.length > 0) segments.push(current);

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-8 w-full" preserveAspectRatio="none" aria-hidden="true">
      {segments.map((segment, index) => {
        if (segment.length === 1) {
          return <circle key={index} cx={segment[0].x} cy={segment[0].y} r="1.5" fill={stroke} />;
        }
        return (
          <polyline
            key={index}
            points={segment.map((point) => `${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(' ')}
            fill="none"
            stroke={stroke}
            strokeWidth="1.5"
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        );
      })}
    </svg>
  );
};

const hasSparkData = (points) =>
  Array.isArray(points) && points.some((value) => typeof value === 'number' && Number.isFinite(value));

const CoinCell = ({ coin }) => {
  const trend = sparkTrend(coin.spark);
  const hasSpark = hasSparkData(coin.spark);
  return (
    <div className="flex min-w-0 flex-col bg-[#07111f] p-4">
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-display text-sm font-semibold tracking-wide text-slate-300">{coin.symbol}</span>
        {typeof coin.change24h === 'number' ? (
          <Delta value={coin.change24h} suffix="%" className="text-xs" />
        ) : (
          <span className="text-xs text-slate-400">—</span>
        )}
      </div>
      <div className="radar-tabular mt-1.5 text-base font-semibold text-slate-50">
        {formatPrice(coin.price) ?? '—'}
      </div>
      <div className="mt-3">
        {hasSpark ? (
          <Sparkline points={coin.spark} />
        ) : (
          <div className="flex h-8 items-center text-[0.65rem] text-slate-400">
            No observations in 14 days
          </div>
        )}
      </div>
      <span className="sr-only">14-day price trend: {trend.text}.</span>
    </div>
  );
};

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
                fetchCoinHistory(symbol, SPARK_FETCH_DAYS),
              ]);
              const window = fillCalendarWindow(history?.data, SPARK_DAYS);
              return {
                symbol,
                price: price?.price,
                change24h: price?.change_24h,
                spark: window.map((day) => (day.hasData && Number.isFinite(day.price) ? day.price : null)),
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
        <h3 className="text-xs font-medium text-slate-400">Other tracked markets</h3>
        <span className="text-[0.68rem] text-slate-400">24h change · sparklines cover 14 UTC calendar days</span>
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
