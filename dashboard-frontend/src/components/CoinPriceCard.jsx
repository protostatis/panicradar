import { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
} from 'recharts';
import { fetchCoinsList, fetchCoinPrice, fetchCoinHistory } from '../api/client';
import { useChartSync } from '../context/ChartSyncContext';
import { formatPrice, formatSignedPercent } from '../utils/format';

const formatAxisDate = (dateStr) => {
  const [year, month, day] = dateStr.split('-').map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  });
};

const changeColor = (value) => {
  if (typeof value !== 'number') return 'text-slate-500';
  if (value > 0) return 'text-green-300';
  if (value < 0) return 'text-red-300';
  return 'text-slate-300';
};

const PriceTooltip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null;
  const price = payload[0]?.value;
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-950/95 p-2.5 text-xs shadow-xl">
      <p className="mb-1 text-slate-500">{formatAxisDate(label)}</p>
      <p className="radar-tabular font-medium text-slate-100">{formatPrice(price) ?? '—'}</p>
    </div>
  );
};

const CoinPriceCard = () => {
  const [coins, setCoins] = useState(['BTC', 'ETH', 'SOL']);
  const [selectedCoin, setSelectedCoin] = useState('BTC');
  const [coinPrice, setCoinPrice] = useState(null);
  const [coinHistory, setCoinHistory] = useState(null);
  const [loading, setLoading] = useState(true);
  const [containerWidth, setContainerWidth] = useState(0);
  const { activeDate, handleMouseMove, handleMouseLeave } = useChartSync();
  const resizeObserverRef = useRef(null);

  const containerRef = useCallback((node) => {
    if (resizeObserverRef.current) {
      resizeObserverRef.current.disconnect();
    }
    if (node) {
      resizeObserverRef.current = new ResizeObserver((entries) => {
        for (const entry of entries) {
          setContainerWidth(entry.contentRect.width);
        }
      });
      resizeObserverRef.current.observe(node);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    const loadCoins = async () => {
      try {
        const data = await fetchCoinsList();
        if (!cancelled && data.coins?.length) {
          setCoins(data.coins);
        }
      } catch (err) {
        console.error('Failed to load coins list:', err);
      }
    };
    loadCoins();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    const loadCoinData = async () => {
      setLoading(true);
      try {
        const [priceData, historyData] = await Promise.all([
          fetchCoinPrice(selectedCoin),
          fetchCoinHistory(selectedCoin, 30),
        ]);
        if (!cancelled) {
          setCoinPrice(priceData);
          setCoinHistory(historyData);
        }
      } catch (err) {
        console.error('Failed to load coin data:', err);
        if (!cancelled) {
          setCoinPrice(null);
          setCoinHistory(null);
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    loadCoinData();
    return () => {
      cancelled = true;
    };
  }, [selectedCoin]);

  const chartData = useMemo(
    () =>
      (coinHistory?.data || [])
        .slice(-30)
        .map((item) => ({ date: item.date, price: item.price })),
    [coinHistory],
  );

  const change30d = coinPrice?.change_30d;
  const lineColor =
    typeof change30d !== 'number' ? '#94a3b8' : change30d >= 0 ? '#34d399' : '#fb7185';

  const domain = useMemo(() => {
    if (!chartData.length) return [0, 100];
    const prices = chartData.map((item) => item.price).filter(Number.isFinite);
    if (!prices.length) return [0, 100];
    const min = Math.min(...prices);
    const max = Math.max(...prices);
    const padding = Math.max((max - min) * 0.12, max * 0.005);
    return [min - padding, max + padding];
  }, [chartData]);

  const periods = [
    { key: '24h', label: '24h', value: coinPrice?.change_24h },
    { key: '7d', label: '7d', value: coinPrice?.change_7d },
    { key: '30d', label: '30d', value: coinPrice?.change_30d },
  ];

  return (
    <div className="radar-panel p-5 sm:p-6">
      <div className="flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex items-center gap-3">
            <div className="relative">
              <label htmlFor="coin-price-select" className="sr-only">Select coin</label>
              <select
                id="coin-price-select"
                value={selectedCoin}
                onChange={(event) => setSelectedCoin(event.target.value)}
                className="appearance-none rounded-lg border border-slate-700/80 bg-slate-900/60 py-1.5 pl-3 pr-8 text-sm font-medium text-slate-200 transition-colors hover:border-slate-600 focus:border-cyan-400/60"
              >
                {coins.map((coin) => (
                  <option key={coin} value={coin}>{coin}</option>
                ))}
              </select>
              <span aria-hidden="true" className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-slate-500">▾</span>
            </div>
            <span className="text-xs text-slate-500">30-day price history</span>
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="radar-tabular font-display text-3xl font-semibold leading-none tracking-tight text-slate-50">
              {loading ? '—' : (formatPrice(coinPrice?.price) ?? '—')}
            </span>
            <span className="text-xs text-slate-500">USD</span>
          </div>
        </div>

        <dl className="flex items-start gap-7 sm:pt-1">
          {periods.map((period) => (
            <div key={period.key}>
              <dt className="text-xs text-slate-500">{period.label}</dt>
              <dd className={`radar-tabular mt-1 text-sm font-medium ${changeColor(period.value)}`}>
                {loading ? '—' : (formatSignedPercent(period.value) ?? '—')}
              </dd>
            </div>
          ))}
        </dl>
      </div>

      {loading ? (
        <div className="mt-5 h-[168px] animate-pulse rounded-xl bg-slate-900/40" />
      ) : chartData.length ? (
        <div
          ref={containerRef}
          className="mt-5 w-full"
          style={{ height: 168, minWidth: 0 }}
          role="img"
          aria-label={`${selectedCoin} price history over 30 days`}
        >
          {containerWidth > 0 && (
            <AreaChart
              data={chartData}
              width={containerWidth}
              height={168}
              margin={{ top: 4, right: 4, left: 0, bottom: 0 }}
              onMouseMove={handleMouseMove}
              onMouseLeave={handleMouseLeave}
            >
              <defs>
                <linearGradient id={`priceGradient-${selectedCoin}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={lineColor} stopOpacity={0.2} />
                  <stop offset="100%" stopColor={lineColor} stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid vertical={false} stroke="#1e293b" strokeDasharray="3 3" />
              <XAxis
                dataKey="date"
                tickFormatter={formatAxisDate}
                tick={{ fill: '#64748b', fontSize: 10 }}
                tickLine={false}
                axisLine={{ stroke: '#1e293b' }}
                minTickGap={48}
              />
              <YAxis hide domain={domain} />
              <Tooltip content={<PriceTooltip />} cursor={{ stroke: '#334155', strokeWidth: 1 }} />
              {activeDate && chartData.some((item) => item.date === activeDate) && (
                <ReferenceLine x={activeDate} stroke="#22d3ee" strokeWidth={1} strokeDasharray="3 3" />
              )}
              <Area
                type="monotone"
                dataKey="price"
                stroke={lineColor}
                strokeWidth={1.8}
                fill={`url(#priceGradient-${selectedCoin})`}
                activeDot={{ r: 3, fill: lineColor, stroke: '#020617', strokeWidth: 2 }}
              />
            </AreaChart>
          )}
        </div>
      ) : (
        <div className="mt-5 flex h-[168px] items-center justify-center rounded-xl border border-dashed border-slate-800/80 text-sm text-slate-500">
          No price history available
        </div>
      )}
    </div>
  );
};

export default CoinPriceCard;
