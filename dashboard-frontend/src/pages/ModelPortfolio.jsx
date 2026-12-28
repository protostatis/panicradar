import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Kicker, Panel, SectionHeader, ToneBadge } from '../components/ui';
import RecordedDiagnosticsPanel from '../components/portfolio/RecordedDiagnosticsPanel';
import ForwardPaperSection from '../components/portfolio/ForwardPaperSection';
import WeeklyInferenceSection from '../components/portfolio/WeeklyInferenceSection';
import useSEO from '../hooks/useSEO';
import { GA_EVENTS, trackEvent } from '../utils/analytics';
import { parseDiagnosticsBundle, resolveRecordedDiagnostics } from '../utils/recordedDiagnostics';
import {
  ALLOCATION_HISTORY_TICKS,
  formatAllocationHistoryTick,
} from '../utils/allocationHistory';
import {
  buildComparisonSeries,
  computeSeriesStats,
  formatModelMoney,
  formatModelSharpe,
  formatWeightDelta,
  formatWeightPercent,
  frameChanges,
  MODEL_ASSETS,
  modelWindowLabel,
  parsePortfolioModels,
  PORTFOLIO_MODELS_URL,
} from '../utils/portfolioModels';

const MODEL_ORDER = ['macro_allocator', 'adaptive_core'];
const PORTFOLIO_DIAGNOSTICS_URL = '/replay/portfolio_diagnostics.json';
const ASSET_COLORS = ['#fb923c', '#818cf8', '#64748b'];
const MODEL_COLORS = { macro_allocator: '#f472b6', adaptive_core: '#22c55e' };

const fmtMetricPercent = (value, digits = 1) =>
  Number.isFinite(value) ? `${value.toFixed(digits)}%` : '—';

const fmtEquity = (value) => formatModelMoney(value);

const tickFormatter = (value) => (typeof value === 'string' ? value.slice(0, 7) : '');

const GrowthTooltip = ({ active, payload, label, modelLabel, benchmarkLabel }) => {
  if (!active || !payload?.length) return null;
  const values = Object.fromEntries(payload.map((entry) => [entry.dataKey, entry.value]));
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-950/95 px-3 py-2 text-xs shadow-xl">
      <p className="font-semibold text-slate-100">{label}</p>
      <p className="mt-1 text-cyan-300">
        {modelLabel}: {fmtEquity(values.model)}
      </p>
      <p className="text-sky-300">
        {benchmarkLabel}: {fmtEquity(values.benchmark)}
      </p>
    </div>
  );
};

const AllocationTooltip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-950/95 px-3 py-2 text-xs shadow-xl">
      <p className="font-semibold text-slate-100">{label}</p>
      {payload.map((entry) => (
        <p key={entry.dataKey} style={{ color: entry.color }}>
          {entry.dataKey}: {Number(entry.value).toFixed(1)}%
        </p>
      ))}
    </div>
  );
};

const MetricCard = ({ label, value, sub, tone = 'text-slate-50' }) => (
  <div className="radar-card min-w-0 p-4">
    <div className="text-[0.65rem] font-semibold uppercase tracking-[0.16em] text-slate-500">
      {label}
    </div>
    <div className={`radar-tabular mt-2 text-2xl font-semibold leading-none ${tone}`}>{value}</div>
    {sub && <div className="mt-1.5 text-xs leading-relaxed text-slate-400">{sub}</div>}
  </div>
);

const MetricGrid = ({ metrics, benchmarkMetrics, activeOnly }) => {
  const rows = [
    {
      label: activeOnly ? 'Active-period growth' : 'Full-period growth',
      value: fmtEquity(metrics.final_value),
      benchmark: fmtEquity(benchmarkMetrics.final_value),
    },
    {
      label: 'CAGR',
      value: fmtMetricPercent(metrics.cagr_pct),
      benchmark: fmtMetricPercent(benchmarkMetrics.cagr_pct),
    },
    {
      label: 'Sharpe',
      value: formatModelSharpe(metrics.sharpe),
      benchmark: formatModelSharpe(benchmarkMetrics.sharpe),
    },
    {
      label: 'Max drawdown',
      value: fmtMetricPercent(metrics.max_drawdown_pct),
      benchmark: fmtMetricPercent(benchmarkMetrics.max_drawdown_pct),
    },
  ];
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {rows.map((row) => (
        <MetricCard
          key={row.label}
          label={row.label}
          value={row.value}
          sub={`Fixed Mix 60/30/10: ${row.benchmark}`}
          tone={row.label === 'Max drawdown' ? 'text-amber-200' : 'text-slate-50'}
        />
      ))}
    </div>
  );
};

const AllocationPanel = ({ model, selectedDate }) => {
  const frames = model.frames;
  const index = Math.max(
    0,
    frames.findIndex((frame) => frame.date === selectedDate),
  );
  const latest = frames[index] || frames.at(-1);
  const prior = index > 0 ? frames[index - 1] : null;
  const weights = latest.weights;
  const deltas = prior ? weights.map((weight, index) => weight - prior.weights[index]) : null;
  return (
    <Panel pad="lg" className="flex min-w-0 flex-col">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Kicker tick>Recorded allocation</Kicker>
          <h2 className="font-display mt-2 text-xl font-semibold tracking-tight text-slate-50">
            {model.label}
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            Decision frame <span className="radar-tabular text-slate-200">{latest.date}</span> ·
            applies to the following 7-day window
          </p>
        </div>
        <ToneBadge
          toneKey={model.id === 'macro_allocator' ? 'warn' : 'neutral'}
          label={model.status_label}
        />
      </div>

      <div className="mt-5 space-y-4">
        {MODEL_ASSETS.map((asset, index) => (
          <div key={asset} className="min-w-0">
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="inline-flex items-center gap-2 font-medium text-slate-200">
                <span
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: ASSET_COLORS[index] }}
                  aria-hidden="true"
                />
                {asset}
              </span>
              <span className="radar-tabular font-semibold text-slate-50">
                {formatWeightPercent(weights[index])}
              </span>
            </div>
            <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full rounded-full"
                style={{ width: `${weights[index] * 100}%`, backgroundColor: ASSET_COLORS[index] }}
              />
            </div>
            <div className="radar-tabular mt-1 flex justify-between text-[0.68rem] text-slate-500">
              <span>
                {prior
                  ? `Prior ${formatWeightPercent(prior.weights[index])} · ${formatWeightDelta(deltas[index])}`
                  : 'No prior frame'}
              </span>
              <span>next-week target</span>
            </div>
          </div>
        ))}
      </div>

      <div className="mt-5 border-t border-slate-800/80 pt-3 text-xs leading-relaxed text-slate-400">
        <p>
          <span className="font-medium text-slate-300">Cost treatment:</span> {model.cost_treatment}
        </p>
        <p className="mt-1">
          <span className="font-medium text-slate-300">Ensemble:</span> {model.ensemble}
        </p>
      </div>
    </Panel>
  );
};

const PerformanceSection = ({ model, benchmark, windowKey, onWindowChange }) => {
  const comparison = useMemo(
    () => buildComparisonSeries(model, benchmark, windowKey),
    [model, benchmark, windowKey],
  );
  const activeOnly = windowKey === 'active' && Boolean(model.active_metrics);
  const benchmarkMetrics = useMemo(() => {
    if (activeOnly) {
      const values = comparison.map((row) => row.benchmark);
      return computeSeriesStats(values) || benchmark?.metrics || null;
    }
    return benchmark?.metrics || null;
  }, [activeOnly, benchmark, comparison]);
  const metrics = activeOnly ? model.active_metrics : model.metrics;

  if (!comparison.length || !benchmarkMetrics) {
    return (
      <Panel pad="lg">
        <p role="status" className="text-sm text-slate-300">
          Performance comparison is unavailable because the Fixed Mix 60/30/10 series is missing
          from this artifact. No substitute benchmark is shown.{' '}
          <Link className="text-cyan-300 underline" to="/portfolio/replay">
            Open the research replay
          </Link>
        </p>
      </Panel>
    );
  }

  return (
    <section className="space-y-4" aria-labelledby="model-performance-heading">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <Kicker tick>Historical performance</Kicker>
          <h2
            id="model-performance-heading"
            className="font-display mt-2 text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl"
          >
            {model.label} vs Fixed Mix 60/30/10
          </h2>
          <p className="mt-1 max-w-3xl text-sm leading-relaxed text-slate-400">
            Both series start at $1,000 at the start of the selected window. Results are
            historical simulations, not live performance. Cost assumptions differ by series.
          </p>
        </div>
        {model.id === 'macro_allocator' && (
          <div
            className="inline-flex shrink-0 rounded-lg border border-slate-700/60 bg-slate-900/60 p-1"
            role="group"
            aria-label="Performance window"
          >
            <button
              type="button"
              aria-pressed={windowKey === 'full'}
              onClick={() => onWindowChange('full')}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                windowKey === 'full'
                  ? 'bg-cyan-400/15 text-cyan-100 ring-1 ring-cyan-300/25'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Full period
            </button>
            <button
              type="button"
              aria-pressed={windowKey === 'active'}
              onClick={() => onWindowChange('active')}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                windowKey === 'active'
                  ? 'bg-cyan-400/15 text-cyan-100 ring-1 ring-cyan-300/25'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Active decisions only
            </button>
          </div>
        )}
      </div>

      {model.id === 'macro_allocator' && (
        <div className="rounded-lg border border-amber-400/25 bg-amber-400/[0.06] px-4 py-3 text-xs leading-relaxed text-slate-300">
          <span className="font-semibold text-amber-200">Warmup convention:</span>{' '}
          {model.window.warmup_end} is the last declared Fixed Mix 60/30/10 warmup frame; active
          decisions begin {model.window.active_start}. Full-period figures include that warmup.
          {!activeOnly && model.active_metrics && (
            <>
              {' '}
              Active-only results since {model.window.active_start}:{' '}
              <span className="radar-tabular text-slate-200">
                {fmtEquity(model.active_metrics.final_value)} · CAGR{' '}
                {fmtMetricPercent(model.active_metrics.cagr_pct)} · Sharpe{' '}
                {formatModelSharpe(model.active_metrics.sharpe)} · Max drawdown{' '}
                {fmtMetricPercent(model.active_metrics.max_drawdown_pct)}
              </span>
              .
            </>
          )}
        </div>
      )}

      <MetricGrid
        metrics={metrics}
        benchmarkMetrics={benchmarkMetrics}
        activeOnly={activeOnly}
      />

      <Panel pad="md">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-display text-base font-semibold text-slate-100">
            Growth of $1,000
          </h3>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <span
                className="h-2 w-4 rounded-full"
                style={{ backgroundColor: MODEL_COLORS[model.id] }}
                aria-hidden="true"
              />
              {model.label}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-4 rounded-full bg-sky-400" aria-hidden="true" />
              Fixed Mix 60/30/10
            </span>
          </div>
        </div>
        <div
          role="img"
          aria-label={`${model.label} versus Fixed Mix 60/30/10 growth of $1,000 over ${
            activeOnly ? 'the active-decision window' : 'the full replay period'
          }`}
        >
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={comparison} margin={{ top: 8, right: 10, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="rgba(148,163,184,0.12)" vertical={false} />
              <XAxis
                dataKey="date"
                tick={{ fill: '#64748b', fontSize: 11 }}
                tickFormatter={tickFormatter}
                minTickGap={48}
                axisLine={false}
                tickLine={false}
              />
              <YAxis
                tick={{ fill: '#64748b', fontSize: 11 }}
                tickFormatter={(value) => `$${Math.round(value).toLocaleString('en-US')}`}
                width={68}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                content={
                  <GrowthTooltip
                    modelLabel={model.label}
                    benchmarkLabel="Fixed Mix 60/30/10"
                  />
                }
              />
              <Line
                type="monotone"
                dataKey="benchmark"
                stroke="#38bdf8"
                strokeWidth={1.5}
                dot={false}
                name="Fixed Mix 60/30/10"
              />
              <Line
                type="monotone"
                dataKey="model"
                stroke={MODEL_COLORS[model.id]}
                strokeWidth={2}
                dot={false}
                name={model.label}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </Panel>
    </section>
  );
};

const AllocationHistorySection = ({ model }) => {
  const data = useMemo(
    () =>
      model.frames.map((frame) => ({
        date: frame.date,
        BTC: frame.weights[0] * 100,
        ETH: frame.weights[1] * 100,
        USD: frame.weights[2] * 100,
      })),
    [model.frames],
  );
  return (
    <section className="space-y-4" aria-labelledby="allocation-history-heading">
      <div>
        <Kicker tick>Allocation history</Kicker>
        <h2
          id="allocation-history-heading"
          className="font-display mt-2 text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl"
        >
          Weekly targets through the replay
        </h2>
        <p className="mt-1 max-w-3xl text-sm leading-relaxed text-slate-400">
          Recorded BTC, ETH, and USD targets ({model.frames.length} weekly frames). The chart and
          table show the same history; hover or use the table for exact values.
        </p>
      </div>
      <Panel pad="md">
        <div className="mb-3 flex flex-wrap items-center gap-4 text-xs text-slate-400">
          {MODEL_ASSETS.map((asset, index) => (
            <span key={asset} className="inline-flex items-center gap-1.5">
              <span
                className="h-2.5 w-2.5 rounded-sm"
                style={{ backgroundColor: ASSET_COLORS[index] }}
                aria-hidden="true"
              />
              <span>{asset}</span>
            </span>
          ))}
        </div>
        <div
          role="img"
          aria-label={`${model.label} stacked weekly allocation to BTC, ETH, and USD from ${model.window.start} to ${model.window.end}`}
        >
          <ResponsiveContainer width="100%" height={260}>
            <AreaChart data={data} margin={{ top: 8, right: 10, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="rgba(148,163,184,0.12)" vertical={false} />
              <XAxis
                dataKey="date"
                tick={{ fill: '#64748b', fontSize: 11 }}
                tickFormatter={tickFormatter}
                minTickGap={48}
                axisLine={false}
                tickLine={false}
              />
              <YAxis
                domain={[0, 100]}
                ticks={ALLOCATION_HISTORY_TICKS}
                tick={{ fill: '#64748b', fontSize: 11 }}
                tickFormatter={formatAllocationHistoryTick}
                width={44}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip content={<AllocationTooltip />} />
              <Area
                type="monotone"
                dataKey="BTC"
                stackId="weights"
                stroke="#fb923c"
                fill="#fb923c"
                fillOpacity={0.55}
              />
              <Area
                type="monotone"
                dataKey="ETH"
                stackId="weights"
                stroke="#818cf8"
                fill="#818cf8"
                fillOpacity={0.55}
              />
              <Area
                type="monotone"
                dataKey="USD"
                stackId="weights"
                stroke="#64748b"
                fill="#64748b"
                fillOpacity={0.55}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
        <details className="mt-4 border-t border-slate-800/80 pt-3">
          <summary className="cursor-pointer text-sm font-medium text-slate-300">
            Show weekly table ({model.frames.length} rows)
          </summary>
          <div className="mt-3 max-h-[26rem] overflow-auto rounded-lg border border-slate-800/80">
            <table className="w-full min-w-[34rem] border-collapse text-left text-xs">
              <caption className="sr-only">
                {model.label} weekly target allocations and equity
              </caption>
              <thead className="sticky top-0 bg-slate-900 text-slate-400">
                <tr>
                  <th scope="col" className="p-2 font-medium">Date</th>
                  {MODEL_ASSETS.map((asset) => (
                    <th scope="col" key={asset} className="p-2 font-medium">
                      {asset}
                    </th>
                  ))}
                  <th scope="col" className="p-2 font-medium">Equity ($1k start)</th>
                </tr>
              </thead>
              <tbody>
                {model.frames
                  .slice()
                  .reverse()
                  .map((frame) => (
                    <tr key={frame.date} className="border-t border-slate-800/70">
                      <td className="radar-tabular p-2 text-slate-300">{frame.date}</td>
                      {frame.weights.map((weight, index) => (
                        <td key={MODEL_ASSETS[index]} className="radar-tabular p-2 text-slate-300">
                          {formatWeightPercent(weight)}
                        </td>
                      ))}
                      <td className="radar-tabular p-2 text-slate-300">
                        {fmtEquity(frame.equity)}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </details>
      </Panel>
    </section>
  );
};

const ChangesSection = ({ model, selectedDate }) => {
  const frames = selectedDate
    ? model.frames.filter((frame) => frame.date <= selectedDate)
    : model.frames;
  const changes = frameChanges(frames, 6).map((change) => {
    const moves = change.deltas
      .map((delta, index) => ({ asset: MODEL_ASSETS[index], delta }))
      .filter(({ delta }) => Math.abs(delta) >= 0.0005)
      .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta));
    return { ...change, moves };
  });
  return (
    <section className="space-y-4" aria-labelledby="allocation-changes-heading">
      <div>
        <Kicker tick>What changed</Kicker>
        <h2
          id="allocation-changes-heading"
          className="font-display mt-2 text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl"
        >
          Last recorded allocation changes
        </h2>
        <p className="mt-1 max-w-3xl text-sm leading-relaxed text-slate-400">
          Observed target-weight changes between consecutive replay frames up to the selected
          frame. The artifact does not record model rationale or feature attribution, so none is
          invented here.
        </p>
      </div>
      <Panel pad="md">
        {changes.length === 0 ? (
          <p className="text-sm text-slate-400">No allocation changes are recorded in this artifact.</p>
        ) : (
          <ol className="divide-y divide-slate-800/70">
            {changes.map((change) => (
              <li key={change.date} className="flex flex-col gap-1 py-3 first:pt-0 last:pb-0 sm:flex-row sm:items-baseline sm:justify-between sm:gap-4">
                <div className="shrink-0">
                  <span className="radar-tabular text-sm font-semibold text-slate-100">
                    {change.date}
                  </span>
                  <span className="ml-2 text-xs text-slate-500">from {change.previousDate}</span>
                </div>
                <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-400">
                  {change.moves.map(({ asset, delta }) => (
                    <span key={asset} className="radar-tabular">
                      {asset}{' '}
                      <span className={delta > 0 ? 'text-cyan-300' : 'text-amber-300'}>
                        {formatWeightDelta(delta)}
                      </span>
                    </span>
                  ))}
                  <span className="text-slate-500">
                    → BTC {formatWeightPercent(change.weights[0])} · ETH{' '}
                    {formatWeightPercent(change.weights[1])} · USD {formatWeightPercent(change.weights[2])}
                  </span>
                </div>
              </li>
            ))}
          </ol>
        )}
      </Panel>
    </section>
  );
};

const ProvenanceSection = ({ catalog, model, benchmark }) => {
  const digest = catalog.provenance?.source_sha256
    ? catalog.provenance.source_sha256.slice(0, 12)
    : 'not recorded';
  return (
    <section className="space-y-4" aria-labelledby="model-provenance-heading">
      <div>
        <Kicker tick>Provenance</Kicker>
        <h2
          id="model-provenance-heading"
          className="font-display mt-2 text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl"
        >
          Where these historical figures come from
        </h2>
      </div>
      <Panel pad="lg" className="space-y-3 text-sm leading-relaxed text-slate-400">
        <p>
          <span className="font-medium text-slate-200">{model.label}:</span> {model.method}; coverage{' '}
          {modelWindowLabel(model)}. {model.status_label}.
        </p>
        {model.gates && (
          <p>
            <span className="font-medium text-slate-200">Research status:</span> {model.gates}
          </p>
        )}
        {model.id === 'adaptive_core' && (
          <p>
            <span className="font-medium text-slate-200">Research note:</span>{' '}
            <Link to="/blog/adaptive-core-research" className="text-cyan-300 underline">
              Inside Adaptive Core: cash cushion, drawdowns, and peaks
            </Link>
            .
          </p>
        )}
        {model.promotion && (
          <p>
            <span className="font-medium text-slate-200">Promotion override:</span>{' '}
            {model.promotion.decision} ({model.promotion.approved_at}); gate decision remains{' '}
            {model.promotion.gate_decision}. Scope: {model.promotion.scope} Rationale:{' '}
            {model.promotion.rationale} Operational activation: {model.promotion.operational_activation}.
          </p>
        )}
        <p>
          <span className="font-medium text-slate-200">Comparison:</span>{' '}
          {benchmark?.label || 'Fixed Mix 60/30/10'} is a weekly-rebalanced constant-weight
          benchmark. {benchmark?.cost_treatment || 'Cost treatment is recorded in the replay.'}
        </p>
        <details
          className="rounded-lg border border-slate-800/80 bg-slate-950/50 px-3.5 py-2.5 text-xs"
          onToggle={(event) =>
            trackEvent(GA_EVENTS.PORTFOLIO_AUDIT_TOGGLE, {
              open: event.currentTarget.open,
              section: 'provenance',
            })
          }
        >
          <summary className="cursor-pointer select-none font-medium text-slate-300 hover:text-cyan-200">
            Audit &amp; provenance (artifact paths and SHA-256)
          </summary>
          <div className="mt-2.5 space-y-1.5 border-t border-slate-800/70 pt-2.5 leading-relaxed text-slate-400">
            <p>
              <span className="font-medium text-slate-300">Model source:</span>{' '}
              <code className="break-all [overflow-wrap:anywhere] text-slate-300">{model.source}</code>
            </p>
            <p>
              <span className="font-medium text-slate-300">Artifact:</span> generated from{' '}
              <code className="break-all [overflow-wrap:anywhere] text-slate-300">
                {catalog.provenance?.source}
              </code>{' '}
              (SHA-256{' '}
              <code className="break-all [overflow-wrap:anywhere] text-slate-300">{digest}…</code>)
              by{' '}
              <code className="break-all [overflow-wrap:anywhere] text-slate-300">
                {catalog.provenance?.generator || 'scripts/cpm_replay/build_portfolio_models.py'}
              </code>
              . Coverage through {catalog.as_of}. This is not a live signal or investment advice.
            </p>
          </div>
        </details>
        <div className="flex flex-wrap gap-x-4 gap-y-2 pt-1 text-xs">
          <Link
            className="text-cyan-300 underline"
            to="/portfolio/replay"
            onClick={() => trackEvent(GA_EVENTS.PORTFOLIO_REPLAY_CLICK, { model: model.id, location: 'provenance' })}
          >
            Research replay
          </Link>
          <Link className="text-cyan-300 underline" to="/portfolio/full">
            Illustrative rules concept (separate)
          </Link>
          <a
            className="text-cyan-300 underline"
            href="/replay/algorithms.html"
            target="_blank"
            rel="noopener noreferrer"
          >
            Algorithm paper ↗
          </a>
        </div>
      </Panel>
    </section>
  );
};

export default function ModelPortfolio() {
  useSEO({
    title: 'Historical Model Portfolio — Research Backtest | PanicRadar',
    description:
      'Replay-backed historical allocations and performance for Macro Allocator and Adaptive Core against Fixed Mix 60/30/10. Research backtests only — not live signals or investment advice.',
    url: 'https://panicradar.ai/portfolio',
    noindex: true,
  });
  const [searchParams, setSearchParams] = useSearchParams();
  const activeView = searchParams.get('view') === 'backtest' ? 'backtest' : 'weekly';
  const [weeklyDecisionDate, setWeeklyDecisionDate] = useState(null);
  const [catalog, setCatalog] = useState(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [diagnosticsBundle, setDiagnosticsBundle] = useState(null);
  const [modelId, setModelId] = useState('macro_allocator');
  const [windowKey, setWindowKey] = useState('full');
  const [selectedDate, setSelectedDate] = useState(null);

  const handleWeeklyDecisionDate = useCallback((date) => {
    setWeeklyDecisionDate(date);
  }, []);

  const chooseView = (nextView) => {
    const next = new URLSearchParams(searchParams);
    if (nextView === 'weekly') {
      next.delete('view');
    } else {
      next.set('view', 'backtest');
    }
    setSearchParams(next, { replace: true });
  };

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    fetch(PORTFOLIO_MODELS_URL, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((raw) => {
        const parsed = parsePortfolioModels(raw);
        if (!parsed) throw new Error('invalid model artifact');
        if (active) setCatalog(parsed);
      })
      .catch((error) => {
        if (error?.name === 'AbortError') return;
        if (active) setLoadFailed(true);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    fetch(PORTFOLIO_DIAGNOSTICS_URL, { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json();
      })
      .then((raw) => {
        const parsed = parseDiagnosticsBundle(raw);
        if (parsed && active) setDiagnosticsBundle(parsed);
      })
      .catch((error) => {
        if (error?.name === 'AbortError') return;
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  const availableModels = useMemo(
    () =>
      MODEL_ORDER.map((id) => catalog?.models?.find((model) => model.id === id)).filter(Boolean),
    [catalog],
  );
  const requestedModel = availableModels.find((model) => model.id === modelId);
  const selectedModel = requestedModel || null;
  const benchmark = catalog?.benchmarks?.find((item) => item.id === 'static') || null;

  const chooseModel = (nextId) => {
    if (nextId !== modelId) {
      trackEvent(GA_EVENTS.PORTFOLIO_MODEL_SWITCH, { model: nextId });
    }
    setModelId(nextId);
    setWindowKey('full');
    setSelectedDate(null);
  };
  const latestDate = selectedModel?.frames?.at(-1)?.date || null;
  const activeDate =
    selectedDate && selectedModel?.frames?.some((frame) => frame.date === selectedDate)
      ? selectedDate
      : latestDate;

  return (
    <div className="space-y-8 sm:space-y-10">
      <header className="radar-reveal space-y-4">
        <SectionHeader
          kicker="Model portfolio · weekly paper & historical replay"
          kickerTick
          title="Model portfolio allocations"
          description="Track the live scheduled weekly Macro Allocator paper target and forward ledger, or explore the pre-launch 2016–2026 historical backtest replay. Research paper only — not live signals or investment advice."
        />
        <div className="flex items-start gap-2.5 rounded-lg border border-amber-400/25 bg-amber-400/[0.06] px-4 py-3">
          <span className="mt-0.5 text-xs text-amber-300" aria-hidden="true">◆</span>
          <p className="text-sm leading-relaxed text-slate-300">
            <span className="font-semibold text-amber-200">Research &amp; paper only.</span>
            {(() => {
              const raw =
                catalog?.disclaimer ||
                'Not live signals, not the PanicRadar rules portfolio, and not investment advice. Cost conventions differ by series.';
              const trimmed = raw.replace(/^Research backtests only[.:\s—–-]*/i, '');
              const formatted = trimmed ? `${trimmed[0].toUpperCase()}${trimmed.slice(1)}` : '';
              return formatted ? <>{' '}{formatted}</> : null;
            })()}
          </p>
        </div>

        <div
          className="inline-flex flex-wrap gap-1.5 rounded-xl border border-slate-800 bg-slate-900/70 p-1.5"
          role="tablist"
          aria-label="Portfolio views"
        >
          <button
            type="button"
            role="tab"
            id="tab-weekly"
            aria-selected={activeView === 'weekly'}
            aria-controls="panel-weekly"
            onClick={() => chooseView('weekly')}
            className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors sm:text-sm ${
              activeView === 'weekly'
                ? 'bg-cyan-400/15 text-cyan-100 ring-1 ring-cyan-300/30'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <span>Weekly Paper &amp; Forward Ledger</span>
            <span className="radar-tabular whitespace-nowrap rounded-full bg-slate-950/70 px-2 py-0.5 text-[0.68rem] font-medium text-cyan-300">
              {weeklyDecisionDate ? `Updated ${weeklyDecisionDate}` : 'Scheduled Fridays'}
            </span>
          </button>
          <button
            type="button"
            role="tab"
            id="tab-backtest"
            aria-selected={activeView === 'backtest'}
            aria-controls="panel-backtest"
            onClick={() => chooseView('backtest')}
            className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-xs font-semibold transition-colors sm:text-sm ${
              activeView === 'backtest'
                ? 'bg-cyan-400/15 text-cyan-100 ring-1 ring-cyan-300/30'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <span>Historical Backtest (2016–2026)</span>
            <span className="radar-tabular whitespace-nowrap rounded-full bg-slate-950/70 px-2 py-0.5 text-[0.68rem] font-medium text-slate-400">
              Frozen {catalog?.as_of || '2026-12-17'}
            </span>
          </button>
        </div>
      </header>

      {activeView === 'weekly' && (
        <div id="panel-weekly" role="tabpanel" aria-labelledby="tab-weekly" className="space-y-4">
          <WeeklyInferenceSection onDecisionDate={handleWeeklyDecisionDate} />
          <ForwardPaperSection />
          <Panel pad="md" className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="text-xs leading-relaxed text-slate-400">
              <span className="font-semibold text-slate-200">Pre-launch historical backtest archive:</span>{' '}
              Inspect the frozen 2016–2026 walk-forward simulation ({catalog?.as_of || '2026-12-17'}, 552 weekly frames) for Macro Allocator and Adaptive Core against Fixed Mix 60/30/10.
            </div>
            <button
              type="button"
              onClick={() => chooseView('backtest')}
              className="shrink-0 self-start rounded-lg border border-slate-700/80 bg-slate-900 px-3 py-1.5 text-xs font-semibold text-cyan-300 transition-colors hover:border-cyan-400/50 hover:text-cyan-200 sm:self-center"
            >
              Open Historical Backtest →
            </button>
          </Panel>
        </div>
      )}

      {activeView === 'backtest' && (
        <div id="panel-backtest" role="tabpanel" aria-labelledby="tab-backtest" className="space-y-8">
          <section className="space-y-4" aria-label="Historical backtest replay">
            <SectionHeader
              kicker="Pre-launch backtest archive · frozen snapshot"
              kickerTick
              title="Replay-backed model allocations"
              description="Static 2016–2026 walk-forward backtest frozen at 2026-12-17. Production Friday cron runs do not overwrite this archive — switch to Weekly Paper above for scheduled live targets."
              actions={
                <span className="radar-chip whitespace-nowrap px-2.5 py-1 text-xs">
                  <span className="text-slate-500">frozen at</span>
                  <span className="radar-tabular text-slate-300">
                    {catalog?.as_of || 'unavailable'}
                  </span>
                </span>
              }
            />
            {weeklyDecisionDate && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-cyan-400/20 bg-cyan-400/[0.05] px-4 py-2.5 text-xs text-slate-300">
                <span>
                  Snapshot frozen <span className="radar-tabular whitespace-nowrap text-slate-100">{catalog?.as_of || '2026-12-17'}</span> — superseded for weekly paper tracking by the{' '}
                  <span className="radar-tabular whitespace-nowrap font-semibold text-cyan-200">{weeklyDecisionDate}</span> scheduled run.
                </span>
                <button
                  type="button"
                  onClick={() => chooseView('weekly')}
                  className="font-semibold text-cyan-300 underline hover:text-cyan-200"
                >
                  View Weekly Paper →
                </button>
              </div>
            )}
          </section>

      {loadFailed && (
        <Panel pad="lg" role="alert">
          <p className="text-sm leading-relaxed text-slate-300">
            The reviewed replay artifact could not be loaded or failed validation. No model numbers
            are substituted. <Link className="text-cyan-300 underline" to="/portfolio/replay">Open the research replay</Link> or{' '}
            <Link className="text-cyan-300 underline" to="/portfolio/full">view the illustrative rules concept</Link>.
          </p>
        </Panel>
      )}

      {!catalog && !loadFailed && (
        <Panel pad="lg">
          <p role="status" className="text-sm text-slate-300">
            Loading the checked replay artifact… This is historical research data, not a live feed.
          </p>
        </Panel>
      )}

      {catalog && (
        <>
          <section className="space-y-4" aria-label="Model selection and allocation">
            <Panel pad="md" className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
              <div className="min-w-0">
                <Kicker tick>Choose a historical model</Kicker>
                <div
                  className="mt-3 inline-flex flex-wrap gap-1 rounded-lg border border-slate-700/60 bg-slate-900/60 p-1"
                  role="group"
                  aria-label="Historical model"
                >
                  {MODEL_ORDER.map((id) => {
                    const model = availableModels.find((item) => item.id === id);
                    return (
                      <button
                        key={id}
                        type="button"
                        aria-pressed={modelId === id}
                        disabled={!model}
                        onClick={() => chooseModel(id)}
                        className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                          modelId === id
                            ? 'bg-cyan-400/15 text-cyan-100 ring-1 ring-cyan-300/25'
                            : 'text-slate-400 hover:text-slate-200'
                        } disabled:cursor-not-allowed disabled:opacity-40`}
                      >
                        {id === 'macro_allocator' ? 'Macro Allocator · experimental paper' : 'Adaptive Core'}
                      </button>
                    );
                  })}
                </div>
                {!requestedModel && (
                  <p className="mt-2 text-xs text-amber-200">
                    The selected model is not present in this artifact. Choose an available model
                    or open the replay; no substitute is shown automatically.
                  </p>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
                <span>
                  Coverage through <span className="radar-tabular whitespace-nowrap text-slate-200">{catalog.as_of}</span>
                </span>
                {selectedModel && (
                  <label className="inline-flex items-center gap-2 text-xs text-slate-400">
                    <span>Historical frame</span>
                    <select
                      id="portfolio-frame"
                      value={activeDate || ''}
                      onChange={(event) => setSelectedDate(event.target.value)}
                      className="min-h-[40px] rounded border border-slate-700 bg-slate-900 py-2 pl-3 pr-3 text-xs text-slate-100"
                    >
                      {selectedModel.frames
                        .slice()
                        .reverse()
                        .map((frame) => (
                          <option key={frame.date} value={frame.date}>
                            {frame.date}
                            {frame.date === latestDate ? ' · latest' : ''}
                          </option>
                        ))}
                    </select>
                  </label>
                )}
                <Link
                  className="text-cyan-300 underline"
                  to={`/portfolio/replay?policy=${modelId === 'macro_allocator' ? 'ch' : 'ai'}`}
                  onClick={() => trackEvent(GA_EVENTS.PORTFOLIO_REPLAY_CLICK, { model: modelId, location: 'header' })}
                >
                  Open corresponding replay →
                </Link>
              </div>
            </Panel>

            {!selectedModel ? (
              <Panel pad="lg">
                <p role="status" className="text-sm text-slate-300">
                  This model is not available in the checked artifact. No substitute model or mock
                  allocation is shown.{' '}
                  <Link className="text-cyan-300 underline" to="/portfolio/replay">
                    Open the research replay
                  </Link>
                  .
                </p>
              </Panel>
            ) : (
              <>
                <div className="grid gap-4 xl:grid-cols-[1.35fr_1fr]">
                  <AllocationPanel model={selectedModel} selectedDate={activeDate} />
                  <Panel pad="lg" className="flex min-w-0 flex-col">
                    <div>
                      <Kicker tick>
                        {activeDate === latestDate ? 'Latest recorded frame' : 'Selected historical frame'}
                      </Kicker>
                      <p className="font-display radar-tabular mt-2 whitespace-nowrap text-2xl font-semibold tracking-tight text-slate-50">
                        {activeDate}
                      </p>
                      <p className="mt-1 text-sm text-slate-400">
                        {selectedModel.label} · {selectedModel.status_label}
                      </p>
                    </div>
                    <dl className="mt-5 space-y-2.5 border-t border-slate-800/80 pt-4 text-xs">
                      <div className="flex flex-wrap justify-between gap-x-3 gap-y-1">
                        <dt className="text-slate-500">Coverage</dt>
                        <dd className="radar-tabular text-right text-slate-300">
                          <span className="whitespace-nowrap">
                            {selectedModel.window.start} → {selectedModel.window.end}
                          </span>
                          {selectedModel.window.warmup_end && selectedModel.window.active_start && (
                            <span className="block text-[0.7rem] text-slate-400">
                              warmup through <span className="whitespace-nowrap">{selectedModel.window.warmup_end}</span> · active from{' '}
                              <span className="whitespace-nowrap">{selectedModel.window.active_start}</span>
                            </span>
                          )}
                        </dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">Historical frames</dt>
                        <dd className="radar-tabular whitespace-nowrap text-slate-300">
                          {selectedModel.frames.length} weekly dates
                        </dd>
                      </div>
                      <div className="flex justify-between gap-3">
                        <dt className="text-slate-500">Seeds recorded</dt>
                        <dd className="radar-tabular text-slate-300">
                          {selectedModel.seed_count ?? '—'}
                        </dd>
                      </div>
                    </dl>
                    <p className="mt-auto border-t border-slate-800/80 pt-4 text-xs leading-relaxed text-slate-500">
                      Each frame is the end of a 7-day window; its target weights apply to the
                      following week. Nothing on this page is a live allocation.
                    </p>
                  </Panel>
                </div>

                <PerformanceSection
                  model={selectedModel}
                  benchmark={benchmark}
                  windowKey={windowKey}
                  onWindowChange={setWindowKey}
                />
                <AllocationHistorySection model={selectedModel} />
                <ChangesSection model={selectedModel} selectedDate={activeDate} />
                <RecordedDiagnosticsPanel
                  diagnostics={(() => {
                    const candidate = resolveRecordedDiagnostics(
                      diagnosticsBundle,
                      selectedModel.id,
                      activeDate,
                    );
                    return candidate && candidate.provenance.source === selectedModel.source
                      ? candidate
                      : null;
                  })()}
                  onAuditToggle={(open) =>
                    trackEvent(GA_EVENTS.PORTFOLIO_AUDIT_TOGGLE, {
                      open,
                      section: 'diagnostics',
                    })
                  }
                />
                <ProvenanceSection
                  catalog={catalog}
                  model={selectedModel}
                  benchmark={benchmark}
                />
              </>
            )}
          </section>
        </>
      )}
        </div>
      )}
    </div>
  );
}
