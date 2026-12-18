import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Area,
  CartesianGrid,
  Cell,
  ComposedChart,
  Line,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { SectionHeader, Panel, Kicker, ToneBadge, tone } from '../components/ui';
import useSEO from '../hooks/useSEO';

/**
 * Model Portfolio — concept mock v2.
 * Goal: show how the model portfolio responds to market panic over time,
 * and why. Allocations, decisions, and figures below are illustrative sample
 * data for evaluating the concept. Not live results or investment advice.
 */

const ALLOCATION = [
  { symbol: 'BTC', key: 'btc', weight: 41, prior: 48, color: '#22d3ee' },
  { symbol: 'ETH', key: 'eth', weight: 31, prior: 37, color: '#818cf8' },
  { symbol: 'SOL', key: 'sol', weight: 13, prior: 15, color: '#34d399' },
  { symbol: 'Cash', key: 'cash', weight: 15, prior: 0, color: '#64748b' },
];

const INVESTED_WEIGHT = ALLOCATION.filter((asset) => asset.key !== 'cash').reduce(
  (sum, asset) => sum + asset.weight,
  0,
);

const ALLOCATION_HISTORY_DATES = [
  'Jun 1', 'Jun 8', 'Jun 15', 'Jun 22', 'Jun 29',
  'Jul 6', 'Jul 13', 'Jul 20', 'Jul 27',
  'Aug 3', 'Aug 10', 'Aug 17', 'Aug 24', 'Aug 31',
  'Sep 7', 'Sep 14', 'Sep 21', 'Sep 28',
  'Oct 5', 'Oct 12', 'Oct 19', 'Oct 26',
  'Nov 2', 'Nov 9', 'Nov 16', 'Nov 23', 'Nov 30',
  'Dec 7', 'Dec 15',
];

const PANIC_HISTORY = [
  38, 44, 52, 64, 71, 66, 57, 49, 42, 39,
  45, 58, 68, 73, 59, 47, 41, 37, 44, 55,
  63, 67, 58, 46, 40, 38, 45, 55, 68,
];

const VOLATILITY_HISTORY = [
  2.8, 3.0, 3.4, 4.6, 5.2, 4.9, 4.1, 3.5, 3.0, 2.8,
  3.1, 3.8, 4.8, 5.4, 4.3, 3.4, 3.0, 2.7, 2.9, 3.6,
  4.4, 4.9, 4.0, 3.3, 2.9, 2.7, 3.0, 3.8, 4.8,
];

const ALLOCATION_HISTORY = ALLOCATION_HISTORY_DATES.map((label, i) => {
  const panic = PANIC_HISTORY[i];
  const riskOff = panic > 60;
  return {
    label,
    date: `${label} 2026`,
    panic,
    volatility: VOLATILITY_HISTORY[i],
    riskOff,
    btc: riskOff ? 41 : 48,
    eth: riskOff ? 31 : 37,
    sol: riskOff ? 13 : 15,
    cash: riskOff ? 15 : 0,
  };
});

const RISK_OFF_EPISODES = ALLOCATION_HISTORY.reduce((count, point, i) => {
  if (!point.riskOff) return count;
  return i === 0 || !ALLOCATION_HISTORY[i - 1].riskOff ? count + 1 : count;
}, 0);

const REASONS = [
  {
    label: 'Panic',
    value: '68',
    unit: '/ 100',
    state: 'Elevated',
    detail: 'Above the 60 threshold — the rule raises cash.',
  },
  {
    label: 'Volatility',
    value: '4.8%',
    unit: '7-day realized',
    state: 'Elevated',
    detail: 'Supports a cautious stance.',
  },
];

const CONTEXT_INPUTS = [
  {
    label: 'Panic score',
    value: '68',
    unit: '/100',
    sub: 'Elevated · 7d avg 52',
    toneKey: 'warn',
    bar: 68,
  },
  {
    label: 'Volatility regime',
    value: '4.8%',
    unit: '7d',
    sub: 'Realized · High regime',
    toneKey: 'warn',
    bar: 76,
  },
  {
    label: 'Crowd read',
    value: 'Fear',
    unit: '',
    sub: 'Fear 31% · Euphoria 8%',
    toneKey: 'bear',
    bar: 31,
  },
  {
    label: 'Source coverage',
    value: '16/43',
    unit: '',
    sub: 'Yielding in 7d · low confidence',
    toneKey: 'neutral',
    bar: 37,
  },
];

const DECISION_LOG = [
  {
    date: '15 Dec 2026',
    action: 'Trim risk · 15% cash',
    trigger: 'Panic 68 · vol 4.8% · coverage 16/43',
    weights: 'BTC 41 · ETH 31 · SOL 13 · Cash 15',
    latest: true,
  },
  {
    date: '07 Dec 2026',
    action: 'Hold target · fully invested',
    trigger: 'Panic 55 · vol 3.8% · coverage 23/43',
    weights: 'BTC 48 · ETH 37 · SOL 15 · Cash 0',
  },
  {
    date: '02 Nov 2026',
    action: 'Return to fully invested',
    trigger: 'Panic 58 · vol 4.0% · coverage 21/43',
    weights: 'BTC 48 · ETH 37 · SOL 15 · Cash 0',
  },
  {
    date: '19 Oct 2026',
    action: 'Trim risk · 15% cash',
    trigger: 'Panic 63 · vol 4.4% · coverage 20/43',
    weights: 'BTC 41 · ETH 31 · SOL 13 · Cash 15',
  },
];

const WHY_DRIVERS = [
  {
    n: '01',
    title: 'Panic score crossed 60',
    reading: '68 / 100 · Elevated · 7d avg 52',
    rule: 'Panic > 60 → scale crypto exposure ×0.85 and hold 15% in cash',
    effect: 'Cash 0 → 15%',
    effectTone: 'warn',
  },
  {
    n: '02',
    title: 'Volatility confirms risk-off',
    reading: '4.8% 7-day realized · High regime',
    rule: 'Vol > 4.5% → cautious stance; no contrarian add',
    effect: 'No add',
    effectTone: 'warn',
  },
  {
    n: '03',
    title: 'Fear without capitulation',
    reading: 'Fear 31% · Euphoria 8% · price flat 72h',
    rule: 'Contrarian add requires panic > 70 plus stable / rising price',
    effect: 'No buy signal',
    effectTone: 'neutral',
  },
  {
    n: '04',
    title: 'Source breadth is thin',
    reading: '16 / 43 sources yielding · 7d',
    rule: 'Below 20-source threshold → no risk add; confidence capped at low',
    effect: 'Confidence: low',
    effectTone: 'warn',
  },
];

const PPO_ACTIONS = [
  { label: 'HOLD BTC', prob: 37, selected: true },
  { label: 'BUY ETH', prob: 29 },
  { label: 'BUY BTC', prob: 17 },
  { label: 'SELL SOL', prob: 9 },
];

const PPO_WEIGHTS = [
  { symbol: 'BTC', weight: 46, color: '#22d3ee' },
  { symbol: 'ETH', weight: 28, color: '#818cf8' },
  { symbol: 'SOL', weight: 11, color: '#34d399' },
  { symbol: 'CASH', weight: 15, color: '#64748b' },
];

const PPO_FACTORS = [
  { label: 'RSI (14)', value: 0.18 },
  { label: 'MACD', value: 0.11 },
  { label: 'OBV trend', value: 0.07 },
  { label: 'BTC 20d trend', value: 0.05 },
  { label: 'VIX level', value: -0.09 },
  { label: 'ATR (14)', value: -0.14 },
  { label: 'Cash ratio', value: -0.04 },
];

const PPO_FACTOR_MAX = 0.2;

const SectionHeading = ({ kicker, title, description, actions, headingId }) => (
  <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
    <div className="min-w-0">
      <Kicker tick>{kicker}</Kicker>
      <h2
        id={headingId}
        className="font-display mt-2 text-xl font-semibold tracking-tight text-slate-50 sm:text-2xl"
      >
        {title}
      </h2>
      {description && (
        <p className="mt-1.5 max-w-3xl text-sm leading-relaxed text-slate-400">{description}</p>
      )}
    </div>
    {actions && <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div>}
  </div>
);

const AllocationTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null;
  const item = payload[0]?.payload;
  if (!item) return null;
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-900/95 px-3 py-2 shadow-xl">
      <div className="flex items-center gap-2 text-xs font-semibold text-slate-100">
        <span
          className="h-2 w-2 rounded-full"
          style={{ backgroundColor: item.color }}
          aria-hidden="true"
        />
        {item.symbol}
      </div>
      <div className="radar-tabular mt-1 text-xs text-slate-400">
        {item.weight}% · prior {item.prior}%
      </div>
    </div>
  );
};

const AllocationHistoryTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null;
  const point = payload[0]?.payload;
  if (!point) return null;

  return (
    <div className="rounded-lg border border-slate-700 bg-slate-900/95 p-3 shadow-xl">
      <p className="text-xs font-medium text-slate-300">{point.date}</p>
      <div className="mt-2 space-y-1 text-xs">
        {ALLOCATION.map((asset) => (
          <div key={asset.symbol} className="flex items-center justify-between gap-6">
            <span className="flex items-center gap-1.5 text-slate-400">
              <span
                className="h-1.5 w-1.5 rounded-full"
                style={{ backgroundColor: asset.color }}
                aria-hidden="true"
              />
              {asset.symbol}
            </span>
            <span className="radar-tabular font-medium text-slate-100">
              {point[asset.key]}%
            </span>
          </div>
        ))}
        <div className="mt-2 flex items-center justify-between gap-6 border-t border-slate-700/80 pt-1.5">
          <span className="text-amber-300">Panic score</span>
          <span className="radar-tabular font-semibold text-amber-200">{point.panic}</span>
        </div>
        <div className="flex items-center justify-between gap-6">
          <span className="text-slate-400">7-day volatility</span>
          <span className="radar-tabular text-slate-300">
            {point.volatility.toFixed(1)}%
          </span>
        </div>
        <div className="flex items-center justify-between gap-6">
          <span className="text-slate-400">Rule state</span>
          <span className={point.riskOff ? 'font-medium text-amber-200' : 'text-slate-300'}>
            {point.riskOff ? 'Risk-off · 15% cash' : 'Fully invested'}
          </span>
        </div>
      </div>
    </div>
  );
};

const MockNotice = () => (
  <div className="flex items-start gap-2.5 rounded-lg border border-amber-400/25 bg-amber-400/[0.06] px-4 py-3">
    <span className="mt-0.5 text-xs text-amber-300" aria-hidden="true">◆</span>
    <p className="text-sm leading-relaxed text-slate-300">
      <span className="font-semibold text-amber-200">Illustrative mock.</span> Allocations,
      decisions, and figures are sample data built to evaluate this concept. No live results or
      trading — not financial advice.
    </p>
  </div>
);

const CurrentStancePanel = () => (
  <Panel accent pad="lg" className="flex flex-col">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <Kicker tick>Current stance</Kicker>
        <div className="mt-2 text-sm text-slate-400">
          Latest decision · 15 Dec 2026 · 09:00 UTC
        </div>
        <h2 className="font-display mt-1 text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
          15% cash, down from fully invested.
        </h2>
      </div>
      <ToneBadge toneKey="warn" label="Risk-off" />
    </div>

    <p className="mt-3 max-w-2xl text-base leading-relaxed text-slate-300">
      The rule raises cash when market panic crosses 60; elevated volatility supports a cautious
      stance.
    </p>

    <div className="mt-5 grid gap-3 sm:grid-cols-2">
      {REASONS.map((reason) => (
        <div key={reason.label} className="radar-card p-4">
          <div className="text-sm text-slate-400">{reason.label}</div>
          <div className="mt-2 flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <span className="radar-tabular text-2xl font-semibold leading-none text-amber-300">
              {reason.value}
            </span>
            <span className="text-sm text-slate-400">{reason.unit}</span>
            <span className="text-sm font-medium text-amber-200">{reason.state}</span>
          </div>
          <p className="mt-2 text-sm leading-relaxed text-slate-300">{reason.detail}</p>
        </div>
      ))}
    </div>

    <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-amber-400/25 bg-amber-400/[0.06] px-4 py-3">
      <span className="mt-0.5 text-xs text-amber-300" aria-hidden="true">◆</span>
      <p className="text-sm leading-relaxed text-slate-300">
        <span className="font-semibold text-amber-200">Limited evidence.</span> 16 of 43 sources
        reported in the last 7 days. This reflects input coverage, not confidence in the outcome.
      </p>
    </div>

    <div className="mt-4 space-y-1.5 border-t border-slate-800/80 pt-3 text-sm leading-relaxed text-slate-400">
      <p>
        <span className="font-medium text-slate-300">Would reverse:</span> panic falls to 60 or
        below → back to fully invested.
      </p>
      <p>
        <span className="font-medium text-slate-300">Tradeoff:</span> cash may cushion a
        drawdown, but it will miss part of a rebound.
      </p>
    </div>
  </Panel>
);

const AllocationPanel = () => (
  <Panel pad="lg" className="flex flex-col">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <Kicker tick>Target allocation</Kicker>
        <h2 className="font-display mt-2 text-xl font-semibold tracking-tight text-slate-50">
          $10,000 paper portfolio
        </h2>
        <p className="mt-1 text-sm text-slate-400">Rules-based · reviewed weekly</p>
      </div>
      <ToneBadge toneKey="accent" glyph={false} label="v0 · rules" />
    </div>

    <div className="mt-5 grid flex-1 items-center gap-4 sm:grid-cols-[180px_1fr]">
      <div
        className="relative mx-auto h-[180px] w-[180px]"
        role="img"
        aria-label="Target allocation donut chart: BTC 41 percent, ETH 31 percent, SOL 13 percent, cash 15 percent"
      >
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={ALLOCATION}
              dataKey="weight"
              nameKey="symbol"
              cx="50%"
              cy="50%"
              innerRadius={56}
              outerRadius={80}
              paddingAngle={2}
              startAngle={90}
              endAngle={-270}
              stroke="none"
            >
              {ALLOCATION.map((asset) => (
                <Cell key={asset.symbol} fill={asset.color} />
              ))}
            </Pie>
            <Tooltip content={<AllocationTooltip />} />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <div className="text-[0.6rem] font-semibold uppercase tracking-[0.16em] text-slate-500">
            invested
          </div>
          <div className="radar-tabular mt-1 text-2xl font-semibold text-slate-50">
            {INVESTED_WEIGHT}%
          </div>
          <div className="radar-tabular mt-0.5 text-xs text-cyan-300">15% cash</div>
        </div>
      </div>

      <div className="min-w-0">
        {ALLOCATION.map((asset) => {
          const delta = asset.weight - asset.prior;
          const deltaLabel =
            delta === 0 ? 'unchanged' : `${delta > 0 ? '+' : '−'}${Math.abs(delta)} pts`;
          const deltaCls =
            delta > 0 ? 'text-slate-300' : delta < 0 ? 'text-amber-300' : 'text-slate-500';
          return (
            <div
              key={asset.symbol}
              className="border-t border-slate-800/70 py-2.5 first:border-t-0 first:pt-0 last:pb-0"
            >
              <div className="flex items-center gap-2">
                <span
                  className="h-2 w-2 shrink-0 rounded-full"
                  style={{ backgroundColor: asset.color }}
                  aria-hidden="true"
                />
                <span className="font-display text-sm font-semibold tracking-wide text-slate-100">
                  {asset.symbol}
                </span>
                <span className="radar-tabular ml-auto text-base font-semibold text-slate-50">
                  {asset.weight}%
                </span>
              </div>
              <div className="mt-0.5 flex items-center justify-between gap-2 pl-4 text-xs">
                <span className="text-slate-500">prior {asset.prior}%</span>
                <span className={`radar-tabular ${deltaCls}`}>{deltaLabel}</span>
              </div>
            </div>
          );
        })}
      </div>
    </div>

    <div className="mt-4 border-t border-slate-800/80 pt-3 text-[0.7rem] text-slate-500">
      Rebalance band ±3 pts · modeled 10 bps cost · no wallet connection
    </div>
  </Panel>
);

const AllocationHistorySection = () => (
  <section
    className="radar-reveal space-y-4"
    style={{ animationDelay: '40ms' }}
    aria-labelledby="allocation-history-heading"
  >
    <SectionHeading
      headingId="allocation-history-heading"
      kicker="Allocation over time"
      title="Allocation through market conditions"
      description="When the panic score is above 60, crypto exposure scales to 85% and 15% sits in cash. When it falls back below 60, the portfolio returns to fully invested. Hover any week to see the split, panic score, and volatility."
      actions={
        <span className="radar-chip px-2.5 py-1 text-xs">
          <span className="text-slate-500">weekly · 6M</span>
          <span className="text-amber-200">mock data</span>
        </span>
      }
    />

    <Panel pad="lg">
      <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-slate-400">
        {ALLOCATION.map((asset) => (
          <span key={asset.symbol} className="inline-flex items-center gap-1.5">
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: asset.color }}
              aria-hidden="true"
            />
            {asset.symbol}
          </span>
        ))}
        <span className="hidden h-3 w-px bg-slate-700 sm:inline" aria-hidden="true" />
        <span className="inline-flex items-center gap-1.5">
          <span className="h-[2px] w-4 rounded-full bg-amber-400" aria-hidden="true" />
          <span className="text-amber-200">Panic score (right axis)</span>
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span
            className="w-4 border-t border-dashed border-amber-400/70"
            aria-hidden="true"
          />
          60 threshold
        </span>
      </div>

      <div
        role="img"
        aria-label="Stacked allocation over six months alongside weekly panic score. When panic rises above 60, cash rises to 15 percent and crypto weights scale down. The latest reading on 15 December is risk-off."
      >
        <ResponsiveContainer width="100%" height={300}>
          <ComposedChart
            data={ALLOCATION_HISTORY}
            margin={{ top: 8, right: 4, left: -8, bottom: 0 }}
          >
            <CartesianGrid stroke="rgba(148,163,184,0.10)" vertical={false} />
            <XAxis
              dataKey="label"
              tick={{ fill: '#64748b', fontSize: 11 }}
              axisLine={false}
              tickLine={false}
              minTickGap={36}
            />
            <YAxis
              yAxisId="alloc"
              domain={[0, 100]}
              ticks={[0, 50, 100]}
              width={40}
              tick={{ fill: '#64748b', fontSize: 11 }}
              axisLine={false}
              tickLine={false}
              tickFormatter={(value) => `${value}%`}
            />
            <YAxis
              yAxisId="panic"
              orientation="right"
              domain={[0, 100]}
              ticks={[0, 100]}
              width={28}
              tick={{ fill: '#64748b', fontSize: 11 }}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip
              content={<AllocationHistoryTooltip />}
              cursor={{ stroke: 'rgba(148,163,184,0.25)', strokeDasharray: '3 3' }}
            />
            <ReferenceLine
              yAxisId="panic"
              y={60}
              stroke="#fbbf24"
              strokeOpacity={0.5}
              strokeDasharray="4 4"
            />
            <Area
              yAxisId="alloc"
              type="stepAfter"
              dataKey="btc"
              stackId="alloc"
              stroke="#22d3ee"
              fill="#22d3ee"
              fillOpacity={0.65}
              strokeWidth={1.4}
            />
            <Area
              yAxisId="alloc"
              type="stepAfter"
              dataKey="eth"
              stackId="alloc"
              stroke="#818cf8"
              fill="#818cf8"
              fillOpacity={0.6}
              strokeWidth={1.4}
            />
            <Area
              yAxisId="alloc"
              type="stepAfter"
              dataKey="sol"
              stackId="alloc"
              stroke="#34d399"
              fill="#34d399"
              fillOpacity={0.6}
              strokeWidth={1.4}
            />
            <Area
              yAxisId="alloc"
              type="stepAfter"
              dataKey="cash"
              stackId="alloc"
              stroke="#64748b"
              fill="#64748b"
              fillOpacity={0.55}
              strokeWidth={1.4}
            />
            <Line
              yAxisId="panic"
              type="monotone"
              dataKey="panic"
              stroke="#fbbf24"
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4, strokeWidth: 0, fill: '#fbbf24' }}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-slate-800/80 pt-3 text-xs text-slate-400">
        <span>Weekly mock readings · allocation follows the 60 panic threshold</span>
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="radar-tabular">
            {RISK_OFF_EPISODES} risk-off episodes · latest active
          </span>
          <span className="text-slate-700" aria-hidden="true">·</span>
          <Link
            to="/portfolio/replay"
            className="font-medium text-cyan-300 transition-colors hover:text-cyan-200"
          >
            Separate GA/LSTM research replay (552 wk) →
          </Link>
        </span>
      </div>
    </Panel>
  </section>
);

const InputsSection = () => (
  <section className="radar-reveal space-y-4" style={{ animationDelay: '80ms' }}>
    <SectionHeading
      kicker="Inputs"
      title="Readings at decision time"
      description="The weekly snapshot behind the latest stance. Timestamped, never backfilled — if coverage is thin, the page says so."
      actions={
        <span className="radar-chip px-2.5 py-1 text-xs">
          <span className="text-slate-500">snapshot</span>
          <span className="radar-tabular text-slate-300">15 Dec 2026 · 09:00 UTC</span>
        </span>
      }
    />

    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {CONTEXT_INPUTS.map((input) => {
        const t = tone(input.toneKey);
        return (
          <div key={input.label} className="radar-card relative p-4">
            <span
              aria-hidden="true"
              className={`absolute bottom-4 left-0 top-4 w-[2px] rounded-full ${t.dot}`}
            />
            <div className="pl-3">
              <div className="flex items-center gap-2">
                <span aria-hidden="true" className={`text-[0.6rem] leading-none ${t.text}`}>
                  {t.glyph}
                </span>
                <h3 className="text-[0.7rem] font-semibold uppercase tracking-[0.18em] text-slate-400">
                  {input.label}
                </h3>
              </div>
              <div className="mt-2 flex items-baseline gap-1.5">
                <span className="radar-tabular text-3xl font-semibold leading-none text-slate-50">
                  {input.value}
                </span>
                {input.unit && (
                  <span className="radar-tabular text-xs text-slate-500">{input.unit}</span>
                )}
              </div>
              <div className="mt-1.5 text-sm text-slate-400">{input.sub}</div>
              <div className="mt-3 h-1 overflow-hidden rounded-full bg-slate-800">
                <div
                  className={`h-full rounded-full ${t.dot}`}
                  style={{ width: `${input.bar}%` }}
                />
              </div>
            </div>
          </div>
        );
      })}
    </div>
  </section>
);

const DecisionLogSection = () => (
  <section className="radar-reveal space-y-4" style={{ animationDelay: '120ms' }}>
    <SectionHeading
      kicker="Decision log"
      title="Every shift, with the trigger that caused it"
      description="Mock history of the rule in action — each row matches the allocation chart above. No hindsight edits."
      actions={
        <span className="radar-chip px-2.5 py-1 text-xs">
          <span className="text-slate-500">history</span>
          <span className="radar-tabular text-slate-300">last 4 entries</span>
        </span>
      }
    />

    <Panel pad="none" className="overflow-hidden">
      <div className="hidden grid-cols-[8.5rem_1.2fr_1.4fr_1.5fr] gap-4 border-b border-slate-800/80 px-5 py-3 text-[0.62rem] font-semibold uppercase tracking-[0.16em] text-slate-500 lg:grid">
        <span>Date</span>
        <span>Move</span>
        <span>Trigger at decision time</span>
        <span>Allocation after</span>
      </div>
      <div className="divide-y divide-slate-800/70">
        {DECISION_LOG.map((row) => (
          <div
            key={`${row.date}-${row.action}`}
            className="grid gap-2 px-5 py-4 transition-colors hover:bg-slate-800/20 lg:grid-cols-[8.5rem_1.2fr_1.4fr_1.5fr] lg:items-center lg:gap-4"
          >
            <div className="radar-tabular text-xs text-slate-400">{row.date}</div>
            <div className="flex flex-wrap items-center gap-2">
              {row.latest && (
                <span className="rounded-full border border-cyan-400/40 bg-cyan-400/10 px-2 py-0.5 text-[0.6rem] font-semibold uppercase tracking-[0.12em] text-cyan-200">
                  Latest
                </span>
              )}
              <span
                className={`text-sm ${
                  row.latest ? 'font-semibold text-slate-100' : 'text-slate-300'
                }`}
              >
                {row.action}
              </span>
            </div>
            <div className="radar-tabular text-xs text-slate-400">{row.trigger}</div>
            <div className="radar-tabular text-xs text-slate-400">{row.weights}</div>
          </div>
        ))}
      </div>
    </Panel>
  </section>
);

const RulesExplainer = () => (
  <div className="grid gap-6 xl:grid-cols-[1.35fr_1fr]">
    <div>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Kicker tick>Published rules</Kicker>
          <h3 className="font-display mt-1.5 text-lg font-semibold text-slate-100">
            Latest rebalance · 15 Dec 2026
          </h3>
        </div>
        <ToneBadge toneKey="warn" label="Risk-off · 15% cash" />
      </div>

      <ol className="mt-4 space-y-3">
        {WHY_DRIVERS.map((driver) => {
          const t = tone(driver.effectTone);
          return (
            <li
              key={driver.n}
              className="flex gap-3 border-t border-slate-800/80 pt-3 first:border-t-0 first:pt-0"
            >
              <span className="radar-tabular mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-cyan-400/25 bg-cyan-400/10 text-[0.65rem] font-semibold text-cyan-300">
                {driver.n}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5">
                  <span className="text-sm font-semibold text-slate-100">{driver.title}</span>
                  <span className={`radar-tabular text-xs font-semibold ${t.text}`}>
                    {driver.effect}
                  </span>
                </div>
                <div className="radar-tabular mt-0.5 text-xs text-slate-400">
                  {driver.reading}
                </div>
                <div className="mt-1 text-xs leading-relaxed text-slate-500">
                  <span className="text-slate-400">Rule:</span> {driver.rule}
                </div>
              </div>
            </li>
          );
        })}
      </ol>
    </div>

    <div className="flex min-w-0 flex-col gap-4 xl:border-l xl:border-slate-800/80 xl:pl-6">
      <div className="radar-card p-4">
        <div className="text-sm font-semibold text-slate-100">Decision rule</div>
        <div className="mt-3 space-y-2 text-sm leading-relaxed text-slate-300">
          <p>
            <span className="font-medium text-cyan-200">Panic &gt; 60</span> → scale crypto
            exposure ×0.85 and hold 15% cash.
          </p>
          <p>
            <span className="font-medium text-cyan-200">Panic ≤ 60</span> → fully invested:
            BTC 48 / ETH 37 / SOL 15.
          </p>
          <p>
            <span className="font-medium text-cyan-200">Contrarian add</span> → requires panic
            above 70 with price stable or rising for 72 hours.
          </p>
        </div>
      </div>

      <div className="rounded-lg border border-amber-400/25 bg-amber-400/[0.06] p-4">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.14em] text-amber-300">
          <span aria-hidden="true">◆</span>
          What would reverse it
        </div>
        <p className="mt-2 text-sm leading-relaxed text-slate-300">
          If the panic score falls to 60 or below, the rule releases the cash buffer and returns
          to fully invested. Elevated volatility is supporting context, not a separate trigger.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-800/80 pt-3">
        <ToneBadge toneKey="warn" label="Low confidence" />
        <span className="text-xs text-slate-500">16 / 43 sources yielding · 7d</span>
      </div>
    </div>
  </div>
);

const PpoExplainer = () => (
  <div className="grid gap-6 xl:grid-cols-2">
    <div className="min-w-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <Kicker tick>Learned policy output</Kicker>
          <h3 className="font-display mt-1.5 text-lg font-semibold text-slate-100">
            Chosen action: HOLD BTC
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ToneBadge toneKey="neutral" label="argmax · 37%" />
          <span className="radar-chip px-2.5 py-1 text-xs">
            <span className="text-slate-500">step</span>
            <span className="radar-tabular text-slate-300">142</span>
          </span>
        </div>
      </div>

      <div className="mt-4 space-y-2.5">
        {PPO_ACTIONS.map((action) => (
          <div key={action.label} className="flex items-center gap-3">
            <span
              className={`radar-tabular w-20 shrink-0 text-xs ${
                action.selected ? 'font-semibold text-cyan-200' : 'text-slate-400'
              }`}
            >
              {action.label}
            </span>
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-slate-800">
              <div
                className={`h-full rounded-full ${action.selected ? 'bg-cyan-400' : 'bg-slate-600'}`}
                style={{ width: `${action.prob * 2.4}%` }}
              />
            </div>
            <span
              className={`radar-tabular w-9 text-right text-xs ${
                action.selected ? 'font-semibold text-cyan-200' : 'text-slate-400'
              }`}
            >
              {action.prob}%
            </span>
          </div>
        ))}
      </div>
      <div className="mt-2 flex items-center justify-between text-[0.68rem] text-slate-500">
        <span>Top 4 of 12 discrete actions</span>
        <span>8% spread across the remaining 8 actions</span>
      </div>

      <div className="mt-5 border-t border-slate-800/80 pt-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Kicker>Illustrative target book</Kicker>
          <span className="text-[0.68rem] text-slate-500">
            derived from simulated policy actions · mock
          </span>
        </div>
        <div className="mt-3 flex h-2.5 overflow-hidden rounded-full bg-slate-800">
          {PPO_WEIGHTS.map((asset) => (
            <div
              key={asset.symbol}
              style={{ width: `${asset.weight}%`, backgroundColor: asset.color }}
              title={`${asset.symbol} ${asset.weight}%`}
            />
          ))}
        </div>
        <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 sm:grid-cols-4">
          {PPO_WEIGHTS.map((asset) => (
            <div key={asset.symbol} className="flex items-center gap-2">
              <span
                className="h-1.5 w-1.5 shrink-0 rounded-full"
                style={{ backgroundColor: asset.color }}
                aria-hidden="true"
              />
              <span className="font-display text-xs font-semibold tracking-wide text-slate-200">
                {asset.symbol}
              </span>
              <span className="radar-tabular ml-auto text-xs text-slate-400">
                {asset.weight}%
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>

    <div className="min-w-0 xl:border-l xl:border-slate-800/80 xl:pl-6">
      <Kicker tick>Why the policy chose HOLD BTC</Kicker>
      <p className="mt-1.5 text-xs text-slate-500">
        Feature influence on the chosen action · mock attribution values
      </p>

      <div className="mt-4 space-y-2">
        {PPO_FACTORS.map((factor) => {
          const positive = factor.value >= 0;
          const width = `${Math.min(50, (Math.abs(factor.value) / PPO_FACTOR_MAX) * 50)}%`;
          return (
            <div key={factor.label} className="flex items-center gap-3">
              <span className="w-24 shrink-0 text-xs text-slate-400">{factor.label}</span>
              <div className="relative h-2 flex-1 overflow-hidden rounded-full bg-slate-800/80">
                <span
                  className="absolute inset-y-0 left-1/2 w-px bg-slate-600"
                  aria-hidden="true"
                />
                <span
                  className={`absolute inset-y-0 rounded-full ${
                    positive ? 'bg-cyan-400' : 'bg-amber-400'
                  }`}
                  style={positive ? { right: '50%', width } : { left: '50%', width }}
                />
              </div>
              <span
                className={`radar-tabular w-12 shrink-0 text-right text-xs ${
                  positive ? 'text-cyan-300' : 'text-amber-300'
                }`}
              >
                {positive ? '+' : '−'}
                {Math.abs(factor.value).toFixed(2)}
              </span>
            </div>
          );
        })}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1 text-[0.68rem] text-slate-500">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 rounded-full bg-cyan-400" aria-hidden="true" />
          supports chosen action
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-1.5 w-1.5 rounded-full bg-amber-400" aria-hidden="true" />
          pushes against it
        </span>
      </div>

      <div className="mt-5 rounded-lg border border-amber-400/25 bg-amber-400/[0.06] p-3">
        <div className="flex items-center gap-2 text-[0.65rem] font-semibold uppercase tracking-[0.16em] text-amber-300">
          <span aria-hidden="true">◆</span>
          Research caveat
        </div>
        <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
          Research preview only. The current checkpoint is fixed to SPY / BND / GLD / BTC-USD and
          used full-series normalization; it must be retrained on PanicRadar’s universe with
          point-in-time preprocessing and walk-forward validation before this becomes a public
          allocation. 37% action probability is not confidence in a trade outcome, and mock
          feature attribution is not causal proof.
        </p>
      </div>
    </div>
  </div>
);

const ExplainabilitySection = ({ mode, setMode }) => {
  const tabClass = (active) =>
    `rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
      active
        ? 'bg-cyan-400/15 text-cyan-100 ring-1 ring-cyan-300/25'
        : 'text-slate-400 hover:text-slate-200'
    }`;

  return (
    <section className="radar-reveal space-y-4" style={{ animationDelay: '160ms' }}>
      <SectionHeading
        kicker="Explainability"
        title="How the decision is made"
        description="Inspect the published rules chain, or switch to the learned-policy lens to see how a model-driven decision could be explained."
        actions={
          <div
            className="inline-flex rounded-lg border border-slate-700/60 bg-slate-900/60 p-1"
            role="group"
            aria-label="Decision explainer mode"
          >
            <button
              type="button"
              aria-pressed={mode === 'rules'}
              className={tabClass(mode === 'rules')}
              onClick={() => setMode('rules')}
            >
              Rules model
            </button>
            <button
              type="button"
              aria-pressed={mode === 'ppo'}
              className={tabClass(mode === 'ppo')}
              onClick={() => setMode('ppo')}
            >
              Learned policy
            </button>
          </div>
        }
      />

      <Panel accent pad="lg">
        {mode === 'rules' ? <RulesExplainer /> : <PpoExplainer />}
      </Panel>
    </section>
  );
};

const FooterPanel = ({ notified, onNotify }) => (
  <Panel pad="lg" className="radar-reveal" style={{ animationDelay: '200ms' }}>
    <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <h2 className="font-display text-lg font-semibold text-slate-100">
          Want to follow this paper portfolio?
        </h2>
        <p className="mt-1 text-sm text-slate-400">
          Mock action — no email or data is collected.
        </p>
      </div>
      <div className="flex flex-col items-start gap-2 sm:items-end">
        <button
          type="button"
          onClick={onNotify}
          disabled={notified}
          className="radar-button-primary px-5 py-2.5 text-sm disabled:cursor-default disabled:opacity-90"
        >
          {notified
            ? 'Interest recorded (mock) ✓'
            : 'Notify me when this paper portfolio launches'}
        </button>
        <p className="text-xs text-slate-500" aria-live="polite">
          {notified
            ? 'Mock only — no email or data was collected.'
            : 'No signup backend connected.'}
        </p>
      </div>
    </div>

    <div className="mt-5 grid gap-4 border-t border-slate-800/80 pt-4 text-xs leading-relaxed text-slate-500 md:grid-cols-3">
      <p>
        <span className="font-semibold text-slate-400">Illustrative mock.</span> Allocations,
        decisions, and figures are sample data created to evaluate the concept.
      </p>
      <p>
        <span className="font-semibold text-slate-400">Paper only.</span> No orders are placed
        and no wallet is connected. The $10,000 notional is simulated.
      </p>
      <p>
        <span className="font-semibold text-slate-400">Not financial advice.</span> Historical
        risk patterns and mock results do not guarantee future outcomes.
      </p>
    </div>
  </Panel>
);

const ModelPortfolio = () => {
  useSEO({
    title: 'Model Portfolio (Mock Preview)',
    description:
      'Illustrative mock of how the PanicRadar model portfolio shifts between fully invested and 15% cash as market panic changes — allocation history, decision triggers, and explainability. Sample data only — not financial advice.',
    url: 'https://panicradar.ai/portfolio',
  });

  const [explainerMode, setExplainerMode] = useState('rules');
  const [notified, setNotified] = useState(false);

  return (
    <div className="mx-auto max-w-6xl space-y-8 sm:space-y-10">
      <header className="radar-reveal space-y-3">
        <SectionHeader
          kicker="Model portfolio · decision science"
          kickerTick
          title="How the model portfolio responds to panic"
          description="A weekly paper portfolio that shifts between fully invested and 15% cash as crowd panic crosses 60. See the current stance, how allocation has moved with market conditions, and why — including the rules and the learned-policy lens behind each decision."
          actions={
            <span className="radar-chip px-2.5 py-1 text-xs">
              <span className="text-slate-500">paper</span>
              <span className="radar-tabular text-slate-300">$10,000</span>
            </span>
          }
        />
        <MockNotice />
      </header>

      <section
        className="radar-reveal grid gap-4 xl:grid-cols-[1.4fr_1fr]"
        style={{ animationDelay: '20ms' }}
        aria-label="Current stance and target allocation"
      >
        <CurrentStancePanel />
        <AllocationPanel />
      </section>

      <AllocationHistorySection />
      <InputsSection />
      <DecisionLogSection />
      <ExplainabilitySection mode={explainerMode} setMode={setExplainerMode} />
      <FooterPanel notified={notified} onNotify={() => setNotified(true)} />

      <div className="flex justify-end">
        <Link
          to="/portfolio/full"
          className="text-sm text-slate-500 transition-colors hover:text-cyan-300"
        >
          Compare with the earlier full mock →
        </Link>
      </div>
    </div>
  );
};

export default ModelPortfolio;
