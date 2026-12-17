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
import { fillCalendarWindow, observedMinMax } from '../utils/chartWindows';

const PRICE_WINDOW_DAYS = 30;
// Fetch extra rows so missing or inclusive cutoff days cannot shorten the
// explicit 30-day UTC calendar window used by the chart.
const PRICE_FETCH_DAYS = 40;

const formatAxisDate = (dateStr) => {
  const [year, month, day] = dateStr.split('-').map(Number);
  return new Date(Date.UTC(year, month - 1, day)).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  });
};

const changeColor = (value) => {
  if (typeof value !== 'number') return 'text-slate-400';
  if (value > 0) return 'text-green-300';
  if (value < 0) return 'text-red-300';
  return 'text-slate-200';
};

const PriceTooltip = ({ active, payload, label }) => {
  if (!active) return null;
  const item = payload?.[0]?.payload;
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-950/95 p-2.5 text-xs shadow-xl">
      <p className="mb-1 text-slate-400">{formatAxisDate(label)} (UTC)</p>
      {item?.hasData && Number.isFinite(item.price) ? (
        <p className="radar-tabular font-medium text-slate-100">
          {formatPrice(item.price)} <span className="font-normal text-slate-400">daily average</span>
        </p>
      ) : (
        <p className="text-slate-400">No observation recorded</p>
      )}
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
          fetchCoinHistory(selectedCoin, PRICE_FETCH_DAYS),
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
    () => fillCalendarWindow(coinHistory?.data, PRICE_WINDOW_DAYS),
    [coinHistory],
  );

  const observedRange = useMemo(() => observedMinMax(chartData, 'price'), [chartData]);
  const observed = useMemo(
    () => chartData.filter((item) => item.hasData && Number.isFinite(item.price)),
    [chartData],
  );
  const firstObserved = observed[0]?.price;
  const lastObserved = observed[observed.length - 1]?.price;
  const lineColor =
    observed.length < 2 || firstObserved === lastObserved
      ? '#94a3b8'
      : lastObserved > firstObserved
        ? '#34d399'
        : '#fb7185';

  const domain = useMemo(() => {
    if (!observedRange) return [0, 100];
    const { min, max } = observedRange;
    const padding = Math.max((max - min) * 0.12, max * 0.005);
    return [min - padding, max + padding];
  }, [observedRange]);

  const periods = [
    { key: '24h', label: '24h vs quote', value: coinPrice?.change_24h },
    { key: '7d', label: '7d vs quote', value: coinPrice?.change_7d },
    { key: '30d', label: '30d vs quote', value: coinPrice?.change_30d },
  ];
  const todayDate = chartData.find((day) => day.isToday)?.date;

  return (
    <div className="radar-panel p-5 sm:p-6">
      <div className="flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-3">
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
              <span aria-hidden="true" className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-slate-400">▾</span>
            </div>
            <span className="text-xs text-slate-400">Latest quote and daily averages</span>
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="radar-tabular font-display text-3xl font-semibold leading-none tracking-tight text-slate-50">
              {loading ? '—' : (formatPrice(coinPrice?.price) ?? '—')}
            </span>
            <span className="text-xs text-slate-400">USD · latest quote</span>
          </div>
        </div>

        <dl className="flex items-start gap-6 sm:pt-1">
          {periods.map((period) => (
            <div key={period.key}>
              <dt className="text-xs text-slate-400">{period.label}</dt>
              <dd className={`radar-tabular mt-1 text-sm font-medium ${changeColor(period.value)}`}>
                {loading ? '—' : (formatSignedPercent(period.value) ?? '—')}
              </dd>
            </div>
          ))}
        </dl>
      </div>

      <div className="mt-5 flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-800/60 pb-2">
        <span className="text-xs font-medium text-slate-400">30 UTC calendar days · daily average price</span>
        <span className="radar-tabular text-xs text-slate-400">
          {loading
            ? 'Loading…'
            : observedRange
              ? `Range ${formatPrice(observedRange.min)} – ${formatPrice(observedRange.max)}`
              : 'No observations'}
        </span>
      </div>

      {loading ? (
        <div className="mt-3 h-[168px] animate-pulse rounded-xl bg-slate-900/40" />
      ) : observedRange ? (
        <>
          <div
            ref={containerRef}
            className="mt-3 w-full"
            style={{ height: 168, minWidth: 0 }}
            aria-describedby="price-history-note"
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
                  tickFormatter={(value) => `${formatAxisDate(value)}${value === todayDate ? '*' : ''}`}
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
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
                  connectNulls={false}
                  stroke={lineColor}
                  strokeWidth={1.8}
                  fill={`url(#priceGradient-${selectedCoin})`}
                  activeDot={{ r: 3, fill: lineColor, stroke: '#020617', strokeWidth: 2 }}
                />
              </AreaChart>
            )}
          </div>
          <p id="price-history-note" className="mt-3 text-xs leading-relaxed text-slate-400">
            Daily average USD prices over the last 30 UTC calendar days; * today is partial and gaps are days without observations. Line color follows the plotted 30-day direction; header changes compare each period with the latest quote.
          </p>
        </>
      ) : (
        <div className="mt-3 flex h-[168px] items-center justify-center rounded-xl border border-dashed border-slate-800/80 text-sm text-slate-400">
          No price observations in the last 30 UTC calendar days
        </div>
      )}
    </div>
  );
};

export default CoinPriceCard;
