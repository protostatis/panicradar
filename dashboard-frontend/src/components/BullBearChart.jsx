import { useMemo, useState, useEffect, useRef, useCallback } from 'react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
} from 'recharts';
import { fetchDailySentiment } from '../api/client';
import { useChartSync } from '../context/ChartSyncContext';

const formatDate = (dateStr) => {
  const [year, month, day] = dateStr.split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
};

const CustomTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null;
  const data = payload[0]?.payload;
  if (!data) return null;
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-950/95 p-3 text-xs shadow-xl">
      <p className="mb-2 text-slate-400">{formatDate(data.date)}</p>
      <div className="space-y-1">
        <p className="flex justify-between gap-5 text-emerald-300">
          <span>Bull phrase</span><span className="radar-tabular">{data.bull_count}</span>
        </p>
        <p className="flex justify-between gap-5 text-rose-300">
          <span>Bear phrase</span><span className="radar-tabular">{data.bear_count}</span>
        </p>
        <p className="flex justify-between gap-5 border-t border-slate-800 pt-1 text-slate-400">
          <span>All scored posts</span><span className="radar-tabular">{data.total_count}</span>
        </p>
      </div>
    </div>
  );
};

const BullBearChart = () => {
  const [data, setData] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [containerWidth, setContainerWidth] = useState(0);
  const resizeObserverRef = useRef(null);
  const { activeDate, handleMouseMove, handleMouseLeave } = useChartSync();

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
    const loadData = async () => {
      try {
        setLoading(true);
        const result = await fetchDailySentiment(14);
        if (!cancelled) {
          // The API window is inclusive of the cutoff date and today, so a
          // 14-day query can return 15 calendar buckets. Keep the latest 14.
          setData((result.data || []).slice(-14));
          setError(null);
        }
      } catch (err) {
        console.error('Failed to load sentiment data:', err);
        if (!cancelled) setError('Failed to load sentiment data');
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    loadData();
    return () => {
      cancelled = true;
    };
  }, []);

  const stats = useMemo(() => {
    if (!data.length) return null;
    const totalBull = data.reduce((sum, day) => sum + day.bull_count, 0);
    const totalBear = data.reduce((sum, day) => sum + day.bear_count, 0);
    const totalPosts = data.reduce((sum, day) => sum + day.total_count, 0);
    const recent = data.slice(-2);
    const recentBull = recent.reduce((sum, day) => sum + day.bull_count, 0);
    const recentBear = recent.reduce((sum, day) => sum + day.bear_count, 0);
    const ratio = totalBear > 0 ? totalBull / totalBear : totalBull > 0 ? Infinity : null;
    const recentRatio = recentBear > 0 ? recentBull / recentBear : recentBull > 0 ? Infinity : null;
    let tilt = 'Balanced';
    if (recentRatio !== null && recentRatio > 1.3) tilt = 'Bullish';
    else if (recentRatio !== null && recentRatio < 0.77) tilt = 'Bearish';
    return { totalBull, totalBear, totalPosts, ratio, recentBull, recentBear, recentRatio, tilt };
  }, [data]);

  if (loading) {
    return (
      <div className="radar-panel p-5 sm:p-6">
        <div className="h-5 w-56 animate-pulse rounded bg-slate-800" />
        <div className="mt-6 h-[250px] animate-pulse rounded-xl bg-slate-900/50" />
      </div>
    );
  }

  if (error || !data.length) {
    return (
      <div className="radar-panel flex h-[300px] items-center justify-center p-6">
        <p className="text-sm text-slate-500">{error || 'No sentiment history available'}</p>
      </div>
    );
  }

  const maxVal = Math.max(...data.map((day) => Math.max(day.bull_count, day.bear_count)), 1);
  const domain = [0, Math.ceil(maxVal * 1.15)];
  const tiltTone = stats.tilt === 'Bullish' ? 'text-emerald-300' : stats.tilt === 'Bearish' ? 'text-rose-300' : 'text-slate-300';

  return (
    <div className="radar-panel p-5 sm:p-6">
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_210px] lg:gap-0">
        <div className="min-w-0 lg:pr-7">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h3 className="font-display text-lg font-semibold text-slate-100">Bull vs bear phrase triggers</h3>
              <p className="mt-1 text-xs text-slate-500">
                14 days · daily counts of posts with literal euphoria or fear phrases
              </p>
            </div>
            <div className={`text-xs ${tiltTone}`}>Recent tilt · {stats.tilt}</div>
          </div>

          <div ref={containerRef} className="mt-4 w-full" style={{ height: 250, minWidth: 0 }} role="img" aria-label="Daily bull and bear phrase trigger counts over the last 14 days">
            {containerWidth > 0 && (
              <BarChart
                data={data}
                width={containerWidth}
                height={250}
                margin={{ top: 8, right: 4, left: -22, bottom: 0 }}
                barGap={2}
                onMouseMove={handleMouseMove}
                onMouseLeave={handleMouseLeave}
              >
                <CartesianGrid vertical={false} stroke="#1e293b" strokeDasharray="3 3" />
                <XAxis
                  dataKey="date"
                  tickFormatter={formatDate}
                  tick={{ fill: '#64748b', fontSize: 10 }}
                  tickLine={false}
                  axisLine={{ stroke: '#1e293b' }}
                  minTickGap={18}
                />
                <YAxis
                  allowDecimals={false}
                  domain={domain}
                  tick={{ fill: '#64748b', fontSize: 10 }}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip content={<CustomTooltip />} cursor={{ fill: 'rgba(148, 163, 184, 0.08)' }} />
                {activeDate && data.some((day) => day.date === activeDate) && (
                  <ReferenceLine x={activeDate} stroke="#22d3ee" strokeWidth={1} strokeDasharray="3 3" />
                )}
                <Bar dataKey="bull_count" fill="#34d399" fillOpacity={0.85} radius={[3, 3, 0, 0]} maxBarSize={10} />
                <Bar dataKey="bear_count" fill="#fb7185" fillOpacity={0.85} radius={[3, 3, 0, 0]} maxBarSize={10} />
              </BarChart>
            )}
          </div>

          <div className="mt-3 flex items-center gap-5 text-xs text-slate-400">
            <span className="inline-flex items-center gap-2"><span className="h-2 w-2 rounded-sm bg-emerald-400/85" aria-hidden="true" />Bull phrase</span>
            <span className="inline-flex items-center gap-2"><span className="h-2 w-2 rounded-sm bg-rose-400/85" aria-hidden="true" />Bear phrase</span>
          </div>
        </div>

        <aside className="border-t border-slate-800/80 pt-5 lg:border-l lg:border-t-0 lg:pl-7 lg:pt-0">
          <div className="text-xs font-medium text-slate-500">14-day balance</div>
          <div className="font-display radar-tabular mt-2 text-3xl font-semibold leading-none text-slate-50">
            {stats.ratio === null ? '—' : stats.ratio === Infinity ? '∞' : stats.ratio.toFixed(2)}
          </div>
          <div className="mt-1 text-xs text-slate-500">bull / bear phrase ratio</div>

          <dl className="mt-5 space-y-2.5 border-y border-slate-800/80 py-4 text-sm">
            <div className="flex items-baseline justify-between gap-3">
              <dt className="text-slate-500">Bull posts</dt>
              <dd className="radar-tabular text-emerald-300">{stats.totalBull}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3">
              <dt className="text-slate-500">Bear posts</dt>
              <dd className="radar-tabular text-rose-300">{stats.totalBear}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3">
              <dt className="text-slate-500">All scored posts</dt>
              <dd className="radar-tabular text-slate-300">{stats.totalPosts.toLocaleString()}</dd>
            </div>
          </dl>

          <div className="mt-4">
            <div className="text-xs text-slate-500">Latest 2 calendar days</div>
            <div className="mt-1.5 text-sm text-slate-300">
              <span className="text-emerald-300">{stats.recentBull} bull</span>
              <span className="mx-1.5 text-slate-600">/</span>
              <span className="text-rose-300">{stats.recentBear} bear</span>
            </div>
            <div className="mt-0.5 text-xs text-slate-500">
              Ratio {stats.recentRatio === null ? '—' : stats.recentRatio === Infinity ? '∞' : stats.recentRatio.toFixed(2)}
            </div>
          </div>
        </aside>
      </div>

      <p className="mt-5 border-t border-slate-800/80 pt-3 text-xs leading-relaxed text-slate-500">
        Daily calendar-day buckets of literal phrase triggers, not all positive or negative sentiment. The headline Panic Score uses its own rolling 24-hour window.
      </p>
    </div>
  );
};

export default BullBearChart;
