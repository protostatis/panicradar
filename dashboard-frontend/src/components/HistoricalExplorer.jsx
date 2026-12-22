import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { fetchHistoryExplorer } from '../api/client';
import { trackEvent, GA_EVENTS } from '../utils/analytics';
import { formatPrice, formatSignedPercent } from '../utils/format';
import {
  DEFAULT_HISTORY_DAYS,
  HISTORY_RANGES,
  buildHistoryCsv,
  formatAxisDate,
  formatCompactUsd,
  formatFullUtcDate,
  formatRangeSpan,
  formatSignedScore,
  summarizeHistory,
} from '../utils/historyExplorer';

const REFRESH_MS = 5 * 60 * 1000;
const SCORE_DISPLAY_EPSILON = 0.0005;

const formatInteger = (value) =>
  typeof value === 'number' && Number.isFinite(value) ? Math.round(value).toString() : '—';

/**
 * A line gap around a single observed day has no line segment to draw. Render
 * a small marker only for those isolated observations so IDs/coverage counts
 * never point at a reading that is visually absent.
 */
const renderIsolatedDot = (props, rows, key, color) => {
  const { cx, cy, index } = props;
  const value = rows[index]?.[key];
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  const hasPrevious =
    typeof rows[index - 1]?.[key] === 'number' && Number.isFinite(rows[index - 1][key]);
  const hasNext =
    typeof rows[index + 1]?.[key] === 'number' && Number.isFinite(rows[index + 1][key]);
  if (hasPrevious || hasNext) return null;
  return (
    <circle
      key={`isolated-${key}-${rows[index].date}`}
      cx={cx}
      cy={cy}
      r={2.5}
      fill={color}
      stroke="#020617"
      strokeWidth={1.5}
      className="history-isolated-observation"
    />
  );
};

const ExplorerTooltip = ({ active, label, rowsByDate, useAdjusted }) => {
  if (!active || !label) return null;
  const row = rowsByDate.get(label);
  if (!row) return null;
  const hasSentiment = typeof row.sentiment_score === 'number';
  const hasPrice = typeof row.btc_price === 'number';
  const hasFearGreed = typeof row.fear_greed_index === 'number';
  return (
    <div className="min-w-48 rounded-lg border border-slate-700 bg-slate-950/95 p-3 text-xs shadow-xl">
      <p className="mb-2 text-slate-400">{formatFullUtcDate(row.date)} (UTC)</p>
      {!hasSentiment && !hasPrice && !hasFearGreed ? (
        <p className="text-slate-400">No observations recorded for this day.</p>
      ) : (
        <div className="space-y-1.5">
          {hasSentiment && (
            <p className="flex justify-between gap-6">
              <span className="inline-flex items-center gap-1.5 text-slate-300">
                <span aria-hidden="true" className="h-2 w-2 rounded-full bg-cyan-400" />
                {useAdjusted ? 'Sentiment aligned (exp.)' : 'Sentiment'}
              </span>
              <span className="radar-tabular text-cyan-200">{formatSignedScore(row.sentiment_score)}</span>
            </p>
          )}
          {hasSentiment &&
            useAdjusted &&
            row.legacy_sample_count > 0 &&
            typeof row.raw_sentiment_score === 'number' &&
            Math.abs(row.raw_sentiment_score - row.sentiment_score) >= SCORE_DISPLAY_EPSILON && (
              <p className="flex justify-between gap-6 pl-3.5 text-[0.68rem] text-slate-400">
                <span>Raw score mean</span>
                <span className="radar-tabular">{formatSignedScore(row.raw_sentiment_score)}</span>
              </p>
            )}
          {hasSentiment && row.sample_count > 0 && (
            <p className="flex justify-between gap-6 text-slate-400">
              <span>
                Posts scored
                {row.legacy_sample_count > 0 && row.current_sample_count > 0
                  ? ` (${row.legacy_sample_count} legacy / ${row.current_sample_count} current)`
                  : ''}
              </span>
              <span className="radar-tabular">{row.sample_count.toLocaleString()}</span>
            </p>
          )}
          {hasPrice && (
            <p className="flex justify-between gap-6">
              <span className="inline-flex items-center gap-1.5 text-slate-300">
                <span aria-hidden="true" className="h-2 w-2 rounded-full bg-amber-300" />
                BTC daily avg
              </span>
              <span className="radar-tabular text-amber-200">{formatPrice(row.btc_price) ?? '—'}</span>
            </p>
          )}
          {hasFearGreed && (
            <p className={`flex justify-between gap-6 text-slate-400 ${hasSentiment || hasPrice ? 'border-t border-slate-800 pt-1.5' : ''}`}>
              <span>Fear &amp; Greed avg</span>
              <span className="radar-tabular">{formatInteger(row.fear_greed_index)}</span>
            </p>
          )}
        </div>
      )}
    </div>
  );
};

const HistoricalExplorer = () => {
  const [rangeDays, setRangeDays] = useState(DEFAULT_HISTORY_DAYS);
  const [response, setResponse] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [refreshWarning, setRefreshWarning] = useState(null);
  const [retryToken, setRetryToken] = useState(0);
  const [showSentiment, setShowSentiment] = useState(true);
  const [showPrice, setShowPrice] = useState(true);
  const [useAdjusted, setUseAdjusted] = useState(false);
  const [showTable, setShowTable] = useState(false);
  const [containerWidth, setContainerWidth] = useState(0);
  const resizeObserverRef = useRef(null);
  const hasLoadedRef = useRef(false);
  const requestSeq = useRef(0);

  const setChartContainer = useCallback((node) => {
    if (resizeObserverRef.current) {
      resizeObserverRef.current.disconnect();
    }
    if (node) {
      if (node.clientWidth > 0) {
        setContainerWidth(node.clientWidth);
      }
      resizeObserverRef.current = new ResizeObserver((entries) => {
        for (const entry of entries) {
          if (entry.contentRect.width > 0) {
            setContainerWidth(entry.contentRect.width);
          }
        }
      });
      resizeObserverRef.current.observe(node);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    let retryTimerId = null;
    const retryDelaysMs = [1500, 3500];
    const load = async (showLoading = false, attempt = 0) => {
      const requestId = ++requestSeq.current;
      if (showLoading) setLoading(true);
      try {
        const result = await fetchHistoryExplorer(rangeDays, {
          forceRefresh: attempt > 0 || retryToken > 0,
        });
        if (cancelled || requestId !== requestSeq.current) return;
        hasLoadedRef.current = true;
        setResponse(result);
        setError(null);
        setRefreshWarning(null);
        setLoading(false);
      } catch (err) {
        if (cancelled || requestId !== requestSeq.current) return;
        const status = err?.response?.status;
        const isClientError = typeof status === 'number' && status >= 400 && status < 500;
        if (!hasLoadedRef.current && attempt < retryDelaysMs.length && !isClientError) {
          retryTimerId = setTimeout(() => {
            if (!cancelled) load(true, attempt + 1);
          }, retryDelaysMs[attempt]);
          return;
        }
        console.error('Failed to load historical explorer data:', err);
        if (hasLoadedRef.current) {
          setRefreshWarning('Could not refresh historical data; showing the last loaded window.');
        } else {
          setError('Historical data could not be loaded.');
        }
        setLoading(false);
      }
    };
    load(true);
    const interval = setInterval(() => load(false), REFRESH_MS);
    return () => {
      cancelled = true;
      requestSeq.current += 1;
      if (retryTimerId !== null) clearTimeout(retryTimerId);
      clearInterval(interval);
    };
  }, [rangeDays, retryToken]);

  const rows = useMemo(() => response?.data || [], [response]);
  const modelAdjustment = response?.model_adjustment || null;
  const cutoverDate = modelAdjustment?.cutover_at?.slice(0, 10) || null;
  const hasLegacySamples = useMemo(
    () => rows.some((row) => (row.legacy_sample_count || 0) > 0),
    [rows],
  );
  const alignmentAvailable = useMemo(
    () =>
      Boolean(modelAdjustment?.experimental) &&
      hasLegacySamples &&
      rows.some((row) => typeof row.adjusted_sentiment_score === 'number'),
    [modelAdjustment, hasLegacySamples, rows],
  );
  const alignmentActive = useAdjusted && alignmentAvailable;
  const liveCurrentPosts =
    typeof modelAdjustment?.calibration_live_current_posts === 'number'
      ? modelAdjustment.calibration_live_current_posts
      : null;
  const calibrationDrift =
    liveCurrentPosts !== null &&
    typeof modelAdjustment?.current_calibration_posts === 'number'
      ? liveCurrentPosts - modelAdjustment.current_calibration_posts
      : null;
  const calibrationStale =
    calibrationDrift !== null &&
    Math.abs(calibrationDrift) >=
      Math.max(500, Math.round((modelAdjustment?.current_calibration_posts || 0) * 0.1));
  const displayRows = useMemo(
    () =>
      rows.map((row) => ({
        ...row,
        raw_sentiment_score: row.sentiment_score,
        sentiment_score:
          alignmentActive && typeof row.adjusted_sentiment_score === 'number'
            ? row.adjusted_sentiment_score
            : row.sentiment_score,
      })),
    [rows, alignmentActive],
  );
  const summary = useMemo(() => summarizeHistory(displayRows), [displayRows]);
  const rowsByDate = useMemo(
    () => new Map(displayRows.map((row) => [row.date, row])),
    [displayRows],
  );

  const sentimentAvailable = summary.sentimentDays > 0;
  const priceAvailable = summary.priceDays > 0;
  const sentimentVisible = showSentiment && sentimentAvailable;
  const priceVisible = showPrice && priceAvailable;
  const hasAnySeries = sentimentAvailable || priceAvailable;
  const hasAnyData = hasAnySeries || summary.hasFearGreed;
  const cutoverInRange = Boolean(
    hasLegacySamples && cutoverDate && rows.some((row) => row.date === cutoverDate),
  );

  const sentimentDomain = useMemo(() => {
    if (!summary.sentimentRange) return [-0.5, 0.5];
    const low = Math.min(summary.sentimentRange.min, 0);
    const high = Math.max(summary.sentimentRange.max, 0);
    const padding = Math.max((high - low) * 0.12, 0.05);
    return [Math.max(-1, low - padding), Math.min(1, high + padding)];
  }, [summary.sentimentRange]);

  const priceDomain = useMemo(() => {
    if (!summary.priceRange) return [0, 100];
    const { min, max } = summary.priceRange;
    const padding = Math.max((max - min) * 0.08, max * 0.01);
    return [Math.max(0, min - padding), max + padding];
  }, [summary.priceRange]);

  const handleRangeChange = (days) => {
    if (days === rangeDays) return;
    trackEvent(GA_EVENTS.HISTORY_RANGE_CHANGE, { days });
    hasLoadedRef.current = false;
    setRangeDays(days);
    setError(null);
    setRefreshWarning(null);
    setLoading(true);
  };

  const handleRetry = () => {
    if (!response) setLoading(true);
    setError(null);
    setRetryToken((token) => token + 1);
  };

  const handleDownloadCsv = () => {
    if (!rows.length) return;
    trackEvent(GA_EVENTS.HISTORY_EXPORT, { days: rangeDays });
    const blob = new Blob([buildHistoryCsv(rows)], { type: 'text/csv;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `panicradar-sentiment-btc-${response.start_date}-to-${response.end_date}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const meanSentimentTone =
    alignmentActive || summary.avgSentiment === null
      ? 'text-slate-100'
      : summary.avgSentiment > 0.1
        ? 'text-green-300'
        : summary.avgSentiment < -0.1
          ? 'text-red-300'
          : 'text-slate-200';
  const priceChangeTone =
    summary.priceChangePct === null
      ? 'text-slate-200'
      : summary.priceChangePct > 0
        ? 'text-green-300'
        : summary.priceChangePct < 0
          ? 'text-red-300'
          : 'text-slate-200';

  return (
    <section
      id="history-explorer"
      className="radar-panel p-5 sm:p-6"
      aria-labelledby="history-explorer-title"
    >
      <div className="flex flex-col gap-5 xl:flex-row xl:items-start xl:justify-between">
        <div className="max-w-2xl">
          <h3
            id="history-explorer-title"
            className="font-display text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl"
          >
            Sentiment vs BTC price
          </h3>
          <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
            Daily averages over explicit UTC calendar windows. Sentiment uses the left axis and BTC price
            uses the right; axes scale independently and missing days stay gaps rather than becoming zero.
          </p>
        </div>

        <div className="flex flex-col items-start gap-2.5 xl:items-end">
          <div
            className="inline-flex rounded-xl border border-slate-800/80 bg-slate-900/40 p-1"
            role="group"
            aria-label="History range"
          >
            {HISTORY_RANGES.map((range) => {
              const active = rangeDays === range.days;
              return (
                <button
                  key={range.days}
                  type="button"
                  aria-pressed={active}
                  title={range.title}
                  onClick={() => handleRangeChange(range.days)}
                  className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors ${
                    active
                      ? 'bg-cyan-400/15 text-cyan-100 ring-1 ring-cyan-300/30'
                      : 'text-slate-400 hover:text-slate-100'
                  }`}
                >
                  {range.label}
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Visible series">
            <button
              type="button"
              aria-pressed={sentimentVisible}
              disabled={!sentimentAvailable}
              onClick={() => setShowSentiment((visible) => !visible)}
              className={`inline-flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                sentimentVisible
                  ? 'border-cyan-400/35 bg-cyan-400/10 text-slate-100'
                  : 'border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              <span aria-hidden="true" className={`h-2 w-2 rounded-full ${sentimentVisible ? 'bg-cyan-400' : 'bg-slate-700'}`} />
              Sentiment score
            </button>
            <button
              type="button"
              aria-pressed={priceVisible}
              disabled={!priceAvailable}
              onClick={() => setShowPrice((visible) => !visible)}
              className={`inline-flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                priceVisible
                  ? 'border-amber-300/35 bg-amber-300/10 text-slate-100'
                  : 'border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              <span aria-hidden="true" className={`h-2 w-2 rounded-full ${priceVisible ? 'bg-amber-300' : 'bg-slate-700'}`} />
              BTC daily avg
            </button>
          </div>

          {alignmentAvailable && (
            <button
              type="button"
              role="switch"
              aria-checked={alignmentActive}
              onClick={() => {
                const next = !alignmentActive;
                setUseAdjusted(next);
                trackEvent(GA_EVENTS.HISTORY_ALIGNMENT_TOGGLE, { enabled: next, days: rangeDays });
              }}
              title="Experimental affine alignment of pre-cutover scores to the current model scale"
              className={`inline-flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                alignmentActive
                  ? 'border-amber-300/35 bg-amber-300/10 text-slate-100'
                  : 'border-slate-800 text-slate-400 hover:text-slate-200'
              }`}
            >
              <span
                aria-hidden="true"
                className={`relative inline-flex h-3.5 w-6 shrink-0 rounded-full transition-colors ${
                  alignmentActive ? 'bg-amber-300/70' : 'bg-slate-700'
                }`}
              >
                <span
                  className={`absolute top-0.5 h-2.5 w-2.5 rounded-full bg-slate-950 transition-transform ${
                    alignmentActive ? 'translate-x-3' : 'translate-x-0.5'
                  }`}
                />
              </span>
              Cutover alignment
              <span className="rounded-full border border-amber-300/30 px-1.5 py-0.5 text-[0.58rem] font-semibold uppercase tracking-[0.1em] text-amber-200">
                Experimental
              </span>
            </button>
          )}
        </div>
      </div>

      {alignmentActive && modelAdjustment && (
        <div className="mt-4 rounded-xl border border-amber-400/25 bg-amber-400/[0.04] p-3 text-xs leading-relaxed text-amber-100/90" role="note">
          <strong className="font-semibold text-amber-200">Experimental model-scale alignment.</strong>{' '}
          Pre-cutover {modelAdjustment.previous_model} scores are mapped to the current{' '}
          {modelAdjustment.current_model} scale with{' '}
          <span className="radar-tabular">{modelAdjustment.slope} × score + {modelAdjustment.intercept}</span>{' '}
          (clipped to −1 to +1), calibrated from{' '}
          {modelAdjustment.legacy_calibration_posts.toLocaleString()} pre-cutover and{' '}
          {modelAdjustment.current_calibration_posts.toLocaleString()} post-cutover scored posts across{' '}
          {modelAdjustment.calibration_start} to {modelAdjustment.calibration_end}.{' '}
          {modelAdjustment.calibration_note}{' '}
          {liveCurrentPosts !== null && (
            <span className={calibrationStale ? 'font-semibold text-amber-200' : undefined}>
              Current-model posts now: {liveCurrentPosts.toLocaleString()} (frozen calibration used{' '}
              {modelAdjustment.current_calibration_posts?.toLocaleString?.() ?? '—'}).{' '}
              {calibrationStale
                ? 'Calibration drift is now material; coefficients may be stale and need paired-model validation. '
                : ''}
            </span>
          )}
          This aligns different time periods and may remove real sentiment differences; raw values remain
          in the tooltip, table, and CSV.
        </div>
      )}

      {response && (refreshWarning || error) && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-400/30 bg-amber-400/[0.06] px-3 py-2 text-xs text-amber-200" role="status">
          <span>{refreshWarning || error}</span>
          <button type="button" onClick={handleRetry} className="font-medium text-amber-100 underline decoration-amber-300/40 underline-offset-2">
            Retry
          </button>
        </div>
      )}

      {loading && !response ? (
        <div
          className="mt-5 flex h-[360px] flex-col items-center justify-center gap-3 rounded-xl border border-slate-800/70 bg-slate-900/40 px-4 text-center"
          aria-busy="true"
          role="status"
        >
          <div className="flex items-end gap-1.5" aria-hidden="true">
            <span className="h-4 w-1.5 animate-pulse rounded-full bg-cyan-400/50" />
            <span className="h-7 w-1.5 animate-pulse rounded-full bg-cyan-400/70" style={{ animationDelay: '150ms' }} />
            <span className="h-5 w-1.5 animate-pulse rounded-full bg-amber-300/60" style={{ animationDelay: '300ms' }} />
            <span className="h-8 w-1.5 animate-pulse rounded-full bg-cyan-400/60" style={{ animationDelay: '450ms' }} />
          </div>
          <p className="text-xs font-medium text-slate-400">
            Loading {rangeDays}-day sentiment &amp; BTC history…
          </p>
        </div>
      ) : error && !response ? (
        <div className="mt-5 flex h-[320px] flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-slate-800/80 px-4 text-center">
          <p className="text-sm text-slate-400">{error}</p>
          <button type="button" onClick={handleRetry} className="radar-button-ghost px-4 py-2 text-xs">
            Try again
          </button>
        </div>
      ) : response && !hasAnyData ? (
        <div className="mt-5 flex h-[260px] flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-slate-800/80 px-4 text-center">
          <p className="text-sm text-slate-300">No sentiment, price, or Fear &amp; Greed observations in this window.</p>
          <p className="text-xs text-slate-400">Try a longer range or return later after data is collected.</p>
        </div>
      ) : response ? (
        <>
          <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-4 border-y border-slate-800/80 py-4 sm:grid-cols-3 lg:grid-cols-5">
            <div>
              <dt className="text-xs text-slate-400">Sentiment coverage</dt>
              <dd className="radar-tabular mt-1.5 text-lg font-semibold text-slate-100">
                {summary.sentimentDays}
                <span className="text-xs font-normal text-slate-400"> / {summary.totalDays} days</span>
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-400">BTC price coverage</dt>
              <dd className="radar-tabular mt-1.5 text-lg font-semibold text-slate-100">
                {summary.priceDays}
                <span className="text-xs font-normal text-slate-400"> / {summary.totalDays} days</span>
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-400">Paired observations</dt>
              <dd className="radar-tabular mt-1.5 text-lg font-semibold text-slate-100">
                {summary.bothDays}
                <span className="text-xs font-normal text-slate-400">
                  {' '}{summary.bothDays === 1 ? 'day' : 'days'}
                </span>
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-400">
                {alignmentActive ? 'Mean aligned sentiment (exp.)' : 'Mean daily sentiment'}
              </dt>
              <dd className={`radar-tabular mt-1.5 text-lg font-semibold ${meanSentimentTone}`}>
                {formatSignedScore(summary.avgSentiment)}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-slate-400">BTC change between observed days</dt>
              <dd className={`radar-tabular mt-1.5 text-lg font-semibold ${priceChangeTone}`}>
                {formatSignedPercent(summary.priceChangePct, 1) ?? '—'}
              </dd>
              {(summary.firstPriceDate || summary.lastPriceDate) && (
                <span className="mt-0.5 block text-[0.65rem] text-slate-400">
                  {formatFullUtcDate(summary.firstPriceDate)} → {formatFullUtcDate(summary.lastPriceDate)}
                </span>
              )}
            </div>
          </dl>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-slate-800/60 pb-2 text-xs text-slate-400">
            <span>
              {formatRangeSpan(response.start_date, response.end_date)}
              {' · '}refreshes every 5 min
              {alignmentActive ? ' · aligned (experimental)' : ' · raw scores'}
              {loading ? ' · updating window…' : ''}
            </span>
            <span>Independent scales · Left: sentiment · Right: BTC daily avg (USD)</span>
          </div>

          {sentimentVisible || priceVisible ? (
            <div
              ref={setChartContainer}
              className={`mt-3 w-full transition-opacity ${loading ? 'opacity-55' : ''}`}
              style={{ height: 330, minWidth: 0 }}
              aria-describedby="history-explorer-note"
              aria-busy={loading}
            >
              {containerWidth > 0 && (
                <ComposedChart
                  aria-label="Historical sentiment, BTC price, and Fear and Greed explorer"
                  data={displayRows}
                  width={containerWidth}
                  height={330}
                  margin={{ top: 8, right: 0, left: 0, bottom: 0 }}
                >
                  <defs>
                    <linearGradient id="explorerPriceGradient" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#fbbf24" stopOpacity={0.16} />
                      <stop offset="100%" stopColor="#fbbf24" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid vertical={false} stroke="#1e293b" strokeDasharray="3 3" />
                  <XAxis
                    dataKey="date"
                    tickFormatter={(value) => formatAxisDate(value, rangeDays)}
                    tick={{ fill: '#94a3b8', fontSize: 11 }}
                    tickLine={false}
                    axisLine={{ stroke: '#1e293b' }}
                    minTickGap={48}
                  />
                  {sentimentVisible && (
                    <YAxis
                      yAxisId="sentiment"
                      orientation="left"
                      width={54}
                      domain={sentimentDomain}
                      tickFormatter={(value) => formatSignedScore(value, 2)}
                      tick={{ fill: '#67e8f9', fontSize: 11 }}
                      tickLine={false}
                      axisLine={false}
                    />
                  )}
                  {priceVisible && (
                    <YAxis
                      yAxisId="price"
                      orientation="right"
                      width={56}
                      domain={priceDomain}
                      tickFormatter={formatCompactUsd}
                      tick={{ fill: '#fcd34d', fontSize: 11 }}
                      tickLine={false}
                      axisLine={false}
                    />
                  )}
                  <Tooltip content={<ExplorerTooltip rowsByDate={rowsByDate} useAdjusted={alignmentActive} />} cursor={{ stroke: '#334155', strokeWidth: 1 }} />
                  {sentimentVisible && (
                    <ReferenceLine
                      y={0}
                      yAxisId="sentiment"
                      stroke="#475569"
                      strokeWidth={1}
                      strokeDasharray="4 4"
                    />
                  )}
                  {cutoverInRange && (
                    <ReferenceLine
                      x={cutoverDate}
                      yAxisId={priceVisible ? 'price' : 'sentiment'}
                      stroke="#fbbf24"
                      strokeOpacity={0.55}
                      strokeWidth={1}
                      strokeDasharray="3 4"
                      label={{
                        value: 'Model cutover',
                        position: 'insideTopRight',
                        fill: '#fbbf24',
                        fontSize: 10,
                      }}
                    />
                  )}
                  {priceVisible && (
                    <Area
                      yAxisId="price"
                      type="monotone"
                      dataKey="btc_price"
                      connectNulls={false}
                      stroke="#fbbf24"
                      strokeWidth={1.7}
                      fill="url(#explorerPriceGradient)"
                      dot={(props) => renderIsolatedDot(props, rows, 'btc_price', '#fbbf24')}
                      activeDot={{ r: 3, fill: '#fbbf24', stroke: '#020617', strokeWidth: 2 }}
                      isAnimationActive={false}
                    />
                  )}
                  {sentimentVisible && (
                    <Line
                      yAxisId="sentiment"
                      type="monotone"
                      dataKey="sentiment_score"
                      connectNulls={false}
                      stroke="#22d3ee"
                      strokeWidth={2}
                      dot={(props) => renderIsolatedDot(props, displayRows, 'sentiment_score', '#22d3ee')}
                      activeDot={{ r: 3, fill: '#22d3ee', stroke: '#020617', strokeWidth: 2 }}
                      isAnimationActive={false}
                    />
                  )}
                </ComposedChart>
              )}
            </div>
          ) : (
            <div className="mt-4 flex h-[240px] items-center justify-center rounded-xl border border-dashed border-slate-800/80 px-4 text-center text-sm text-slate-400">
              {hasAnySeries
                ? 'Select sentiment or price to display a series.'
                : 'No sentiment or price series in this window. Fear & Greed rows remain available in the table and CSV export.'}
            </div>
          )}

          <div id="history-explorer-note" className="mt-3 space-y-1.5 text-xs leading-relaxed text-slate-400">
            <p>
              Sentiment is the mean of scored posts grouped by recorded post date (publication time, or crawl time when publication is unavailable); backfills or re-scoring can revise history. Low-volume days can be noisy, so the tooltip shows the scored-post count. BTC price is the daily average, and the change above compares the first and last observed daily averages. Fear &amp; Greed is a rounded daily average of available observations.
            </p>
            <p>
              Axes scale independently; crossing lines do not indicate equal values. Coverage counts days with at least one observation, not complete intraday coverage, and summary statistics equally weight observed days. Shared dates describe co-movement, not causation; today is partial.
            </p>
            {modelAdjustment && hasLegacySamples ? (
              <p>
                {alignmentActive
                  ? 'Chart and summary use the experimental cutover alignment above; raw and adjusted values remain in the table and CSV.'
                  : `Scores before ${formatFullUtcDate(cutoverDate)} used ${modelAdjustment.previous_model}; later scores use ${modelAdjustment.current_model}. Raw scores contain a model-scale break; enable experimental cutover alignment to compare across it.`}
              </p>
            ) : modelAdjustment?.active_model ? (
              <p>
                Market-discussion Reddit posts across this window are uniformly scored by{' '}
                <span className="font-mono text-slate-300">{modelAdjustment.active_model}</span>{' '}
                (exchange-support, scam-report, wallet-help, and tax subreddits excluded).
              </p>
            ) : null}
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-800/80 pt-3 text-xs">
            <button
              type="button"
              aria-expanded={showTable}
              onClick={() => setShowTable((visible) => !visible)}
              className="inline-flex items-center gap-1.5 font-medium text-cyan-300 transition-colors hover:text-cyan-200"
            >
              {showTable ? 'Hide' : 'View'} daily data ({rows.length} days)
              <span aria-hidden="true" className={`transition-transform ${showTable ? 'rotate-45' : ''}`}>+</span>
            </button>
            <button
              type="button"
              onClick={handleDownloadCsv}
              className="font-medium text-slate-300 transition-colors hover:text-cyan-200"
            >
              Download CSV
            </button>
            <span className="radar-tabular ml-auto text-slate-400">
              {summary.bothDays} {summary.bothDays === 1 ? 'day' : 'days'} with both observations
            </span>
          </div>

          {showTable && (
            <div
              className="mt-3 max-h-80 overflow-auto rounded-lg border border-slate-800/70"
              tabIndex={0}
              role="region"
              aria-label="Scrollable daily historical data table"
            >
              <table className="w-full min-w-[760px] text-left text-xs">
                <caption className="sr-only">
                  Daily raw and experimentally aligned sentiment score, scored-post count, BTC daily average price, and Fear &amp; Greed for the selected historical window
                </caption>
                <thead className="sticky top-0 bg-slate-900 text-slate-400">
                  <tr>
                    <th scope="col" className="px-3 py-2 font-medium">Date (UTC)</th>
                    <th scope="col" className="px-3 py-2 text-right font-medium">
                      {alignmentAvailable ? 'Sentiment raw' : 'Sentiment avg'}
                    </th>
                    {alignmentAvailable && (
                      <th scope="col" className="px-3 py-2 text-right font-medium">Aligned (exp.)</th>
                    )}
                    <th scope="col" className="px-3 py-2 text-right font-medium">Posts scored</th>
                    <th scope="col" className="px-3 py-2 text-right font-medium">BTC daily avg</th>
                    <th scope="col" className="px-3 py-2 text-right font-medium">Fear &amp; Greed avg</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {[...rows].reverse().map((row) => (
                    <tr key={row.date}>
                      <th scope="row" className="px-3 py-2 font-normal text-slate-200">{formatFullUtcDate(row.date)}</th>
                      <td className="radar-tabular px-3 py-2 text-right text-slate-300">{formatSignedScore(row.sentiment_score)}</td>
                      {alignmentAvailable && (
                        <td className="radar-tabular px-3 py-2 text-right text-amber-200/85">{formatSignedScore(row.adjusted_sentiment_score)}</td>
                      )}
                      <td className="radar-tabular px-3 py-2 text-right text-slate-300">
                        {row.sample_count > 0 ? row.sample_count.toLocaleString() : '—'}
                      </td>
                      <td className="radar-tabular px-3 py-2 text-right text-slate-300">{formatPrice(row.btc_price) ?? '—'}</td>
                      <td className="radar-tabular px-3 py-2 text-right text-slate-300">{formatInteger(row.fear_greed_index)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}
    </section>
  );
};

export default HistoricalExplorer;
