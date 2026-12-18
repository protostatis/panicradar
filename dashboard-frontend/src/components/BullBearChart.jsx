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
import { fillCalendarWindow, sumObserved } from '../utils/chartWindows';

const WINDOW_DAYS = 14;
const MIN_RECENT_TRIGGERS = 10;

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
      <p className="mb-2 text-slate-400">{formatDate(data.date)} (UTC)</p>
      {data.hasData ? (
        <div className="space-y-1">
          <p className="flex justify-between gap-5 text-green-300">
            <span>Bull phrase</span><span className="radar-tabular">{data.bull_count}</span>
          </p>
          <p className="flex justify-between gap-5 text-red-300">
            <span>Bear phrase</span><span className="radar-tabular">{data.bear_count}</span>
          </p>
          <p className="flex justify-between gap-5 border-t border-slate-800 pt-1 text-slate-400">
            <span>All scored posts</span><span className="radar-tabular">{data.total_count}</span>
          </p>
        </div>
      ) : (
        <p className="text-slate-400">No observations recorded for this day.</p>
      )}
    </div>
  );
};

const BullBearChart = () => {
  const [data, setData] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refreshWarning, setRefreshWarning] = useState(null);
  const [containerWidth, setContainerWidth] = useState(0);
  const hasLoadedRef = useRef(false);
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
    let sequence = 0;
    const loadData = async (showLoading = false) => {
      const requestId = ++sequence;
      if (showLoading) setLoading(true);
      try {
        const result = await fetchDailySentiment(WINDOW_DAYS);
        if (cancelled || requestId !== sequence) return;
        // Align sparse API rows to explicit UTC dates so missing days stay
        // visible as gaps and the window always ends on today (UTC).
        hasLoadedRef.current = true;
        setData(fillCalendarWindow(result.data, WINDOW_DAYS));
        setError(null);
        setRefreshWarning(null);
      } catch (err) {
        if (cancelled || requestId !== sequence) return;
        console.error('Failed to load sentiment data:', err);
        if (hasLoadedRef.current) {
          setRefreshWarning('Could not refresh sentiment history; showing the last loaded data.');
        } else {
          setError('Failed to load sentiment data');
        }
      } finally {
        if (!cancelled && requestId === sequence) setLoading(false);
      }
    };
    loadData(true);
    const interval = setInterval(() => loadData(false), 5 * 60 * 1000);
    return () => {
      cancelled = true;
      sequence += 1;
      clearInterval(interval);
    };
  }, []);

  const stats = useMemo(() => {
    if (!data.length) return null;
    const observedDays = data.filter((day) => day.hasData).length;
    const totalBull = sumObserved(data, 'bull_count');
    const totalBear = sumObserved(data, 'bear_count');
    const totalPosts = sumObserved(data, 'total_count');
    const recent = data.slice(-2);
    const recentHasData = recent.some((day) => day.hasData);
    const recentBull = sumObserved(recent, 'bull_count');
    const recentBear = sumObserved(recent, 'bear_count');
    const recentTriggers = recentBull + recentBear;
    const ratio = totalBear > 0 ? totalBull / totalBear : totalBull > 0 ? Infinity : null;
    const recentRatio =
      !recentHasData || recentTriggers === 0
        ? null
        : recentBear > 0
          ? recentBull / recentBear
          : Infinity;

    let tilt = 'No observations';
    if (recentHasData) {
      if (recentTriggers === 0) tilt = 'No phrase triggers';
      else if (recentTriggers < MIN_RECENT_TRIGGERS) tilt = 'Low sample';
      else if (recentRatio > 1.3) tilt = 'Bullish';
      else if (recentRatio < 0.77) tilt = 'Bearish';
      else tilt = 'Balanced';
    }

    return {
      observedDays,
      hasObservedData: observedDays > 0,
      totalBull,
      totalBear,
      totalPosts,
      ratio,
      recentHasData,
      recentBull,
      recentBear,
      recentRatio,
      tilt,
      recentLabel: `${formatDate(recent[0].date)}–${formatDate(recent[1].date)}`,
    };
  }, [data]);

  if (loading) {
    return (
      <div className="radar-panel p-5 sm:p-6">
        <div className="h-5 w-56 animate-pulse rounded bg-slate-800" />
        <div className="mt-6 h-[250px] animate-pulse rounded-xl bg-slate-900/50" />
      </div>
    );
  }

  if (error || !stats?.hasObservedData) {
    return (
      <div className="radar-panel flex h-[300px] items-center justify-center p-6">
        <p className="text-sm text-slate-400">{error || 'No sentiment observations in the last 14 calendar days'}</p>
      </div>
    );
  }

  const maxVal = Math.max(
    ...data.map((day) => Math.max(day.hasData ? day.bull_count : 0, day.hasData ? day.bear_count : 0)),
    1,
  );
  const domain = [0, Math.ceil(maxVal * 1.15)];
  const tiltTone =
    stats.tilt === 'Bullish'
      ? 'text-green-300'
      : stats.tilt === 'Bearish'
        ? 'text-red-300'
        : 'text-slate-400';
  const todayDate = data.find((day) => day.isToday)?.date;

  return (
    <div className="radar-panel p-5 sm:p-6">
      {refreshWarning && (
        <p className="mb-4 rounded-lg border border-amber-400/30 bg-amber-400/[0.06] px-3 py-2 text-xs text-amber-200" role="status">
          {refreshWarning}
        </p>
      )}
      <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <div className="min-w-0 lg:pr-2">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h3 className="font-display text-lg font-semibold text-slate-100">Bull vs bear phrase triggers</h3>
              <p className="mt-1 text-xs text-slate-400">
                {WINDOW_DAYS} UTC calendar days ending today · gaps mean no observations · refreshes every 5 min
              </p>
            </div>
            <div className={`text-xs ${tiltTone}`}>Recent 2-day tilt · {stats.tilt}</div>
          </div>

          <div ref={containerRef} className="mt-4 w-full" style={{ height: 250, minWidth: 0 }} aria-describedby="bull-bear-chart-note">
            {containerWidth > 0 && (
              <BarChart
                data={data}
                width={containerWidth}
                height={250}
                margin={{ top: 8, right: 4, left: -22, bottom: 0 }}
                aria-label="Bull versus bear phrase trigger counts over the last 14 days"
                barGap={2}
                onMouseMove={handleMouseMove}
                onMouseLeave={handleMouseLeave}
              >
                <CartesianGrid vertical={false} stroke="#1e293b" strokeDasharray="3 3" />
                <XAxis
                  dataKey="date"
                  tickFormatter={(value) => `${formatDate(value)}${value === todayDate ? '*' : ''}`}
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  tickLine={false}
                  axisLine={{ stroke: '#1e293b' }}
                  minTickGap={18}
                />
                <YAxis
                  allowDecimals={false}
                  domain={domain}
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip content={<CustomTooltip />} cursor={{ fill: 'rgba(148, 163, 184, 0.08)' }} />
                {activeDate && data.some((day) => day.date === activeDate) && (
                  <ReferenceLine x={activeDate} stroke="#22d3ee" strokeWidth={1} strokeDasharray="3 3" />
                )}
                <Bar dataKey="bull_count" fill="#4ade80" fillOpacity={0.85} radius={[3, 3, 0, 0]} maxBarSize={10} />
                <Bar dataKey="bear_count" fill="#f87171" fillOpacity={0.85} radius={[3, 3, 0, 0]} maxBarSize={10} />
              </BarChart>
            )}
          </div>

          <div className="mt-3 flex flex-wrap items-center gap-5 text-xs text-slate-400">
            <span className="inline-flex items-center gap-2"><span className="h-2 w-2 rounded-sm bg-green-400/85" aria-hidden="true" />Bull phrase trigger</span>
            <span className="inline-flex items-center gap-2"><span className="h-2 w-2 rounded-sm bg-red-400/85" aria-hidden="true" />Bear phrase trigger</span>
            <span className="text-slate-400">* Today (UTC) is partial</span>
          </div>
        </div>

        <aside className="border-t border-slate-800/80 pt-5 lg:border-l lg:border-t-0 lg:pl-7 lg:pt-0">
          <div className="text-xs font-medium text-slate-400">14-day balance</div>
          <div className="font-display radar-tabular mt-2 text-3xl font-semibold leading-none text-slate-50">
            {stats.ratio === null ? '—' : stats.ratio === Infinity ? '∞' : stats.ratio.toFixed(2)}
          </div>
          <div className="mt-1 text-xs text-slate-400">bull / bear phrase ratio</div>

          <dl className="mt-5 space-y-2.5 border-y border-slate-800/80 py-4 text-sm">
            <div className="flex items-baseline justify-between gap-3">
              <dt className="text-slate-400">Bull phrase posts</dt>
              <dd className="radar-tabular text-green-300">{stats.totalBull}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3">
              <dt className="text-slate-400">Bear phrase posts</dt>
              <dd className="radar-tabular text-red-300">{stats.totalBear}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3">
              <dt className="text-slate-400">All scored posts</dt>
              <dd className="radar-tabular text-slate-300">{stats.totalPosts.toLocaleString()}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3">
              <dt className="text-slate-400">Days with observations</dt>
              <dd className="radar-tabular text-slate-300">{stats.observedDays} / {WINDOW_DAYS}</dd>
            </div>
          </dl>

          <div className="mt-4">
            <div className="text-xs text-slate-400">{stats.recentLabel} · latest 2 UTC days</div>
            {stats.recentHasData ? (
              <>
                <div className="mt-1.5 text-sm text-slate-300">
                  <span className="text-green-300">{stats.recentBull} bull</span>
                  <span className="mx-1.5 text-slate-400">/</span>
                  <span className="text-red-300">{stats.recentBear} bear</span>
                </div>
                <div className="mt-0.5 text-xs text-slate-400">
                  Ratio {stats.recentRatio === null ? '—' : stats.recentRatio === Infinity ? '∞' : stats.recentRatio.toFixed(2)}
                  {stats.tilt === 'Low sample' && ` · needs ${MIN_RECENT_TRIGGERS}+ triggers to label a tilt`}
                </div>
              </>
            ) : (
              <div className="mt-1.5 text-sm text-slate-400">No observations in these two days</div>
            )}
          </div>
        </aside>
      </div>

      <p id="bull-bear-chart-note" className="mt-5 border-t border-slate-800/80 pt-3 text-xs leading-relaxed text-slate-400">
        Counts only posts with a literal euphoria or fear phrase; posts with both are excluded. Missing days are not filled with zero, and today’s bucket is partial. The headline Panic Score uses its own rolling 24-hour window and final-score thresholds.
      </p>

      <details className="group mt-3 border-t border-slate-800/80 pt-3">
        <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 text-xs font-medium text-cyan-300 transition-colors hover:text-cyan-200 [&::-webkit-details-marker]:hidden">
          View 14-day daily counts
          <span aria-hidden="true" className="transition-transform group-open:rotate-45">+</span>
        </summary>
        <div className="mt-3 max-h-64 overflow-auto rounded-lg border border-slate-800/70">
          <table className="w-full min-w-[520px] text-left text-xs">
            <caption className="sr-only">
              Daily bull and bear literal phrase trigger counts for the last 14 UTC calendar days
            </caption>
            <thead className="sticky top-0 bg-slate-900 text-slate-400">
              <tr>
                <th scope="col" className="px-3 py-2 font-medium">Date (UTC)</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">Bull triggers</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">Bear triggers</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">All scored</th>
                <th scope="col" className="px-3 py-2 font-medium">Note</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {[...data].reverse().map((day) => (
                <tr key={day.date}>
                  <th scope="row" className="px-3 py-2 font-normal text-slate-200">
                    {formatDate(day.date)}
                  </th>
                  <td className="radar-tabular px-3 py-2 text-right text-slate-300">
                    {day.hasData ? day.bull_count : '—'}
                  </td>
                  <td className="radar-tabular px-3 py-2 text-right text-slate-300">
                    {day.hasData ? day.bear_count : '—'}
                  </td>
                  <td className="radar-tabular px-3 py-2 text-right text-slate-300">
                    {day.hasData ? day.total_count : '—'}
                  </td>
                  <td className="px-3 py-2 text-slate-400">
                    {day.isToday ? 'Today (partial)' : day.hasData ? '' : 'No observations'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
};

export default BullBearChart;
