import { Link } from 'react-router-dom';
import {
  PieChart,
  Pie,
  Cell,
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from 'recharts';
import { SectionHeader, Panel, Kicker, ToneBadge, tone } from '../components/ui';
import useSEO from '../hooks/useSEO';

/**
 * Model Portfolio — product concept mock.
 * All allocations, decisions, and performance figures below are illustrative
 * sample data, not live results and not investment advice.
 */

const NOTIONAL = 10000;

const ASSETS = [
  { symbol: 'BTC', color: '#22d3ee', weight: 41, prior: 48, risk: 58, note: 'Core risk anchor' },
  { symbol: 'ETH', color: '#818cf8', weight: 31, prior: 37, risk: 30, note: 'High beta · correlated' },
  { symbol: 'SOL', color: '#34d399', weight: 13, prior: 15, risk: 12, note: 'Vol-scaled sleeve' },
  { symbol: 'CASH', color: '#64748b', weight: 15, prior: 0, risk: 0, note: 'Dry powder' },
];

const WHY_DRIVERS = [
  {
    n: '01',
    title: 'Panic score crossed 60',
    reading: '68 / 100 · Elevated · 7d avg 52',
    rule: 'Panic > 60 → scale crypto exposure ×0.85 and park 15% in cash',
    effect: 'Cash +15 pts',
    effectTone: 'warn',
  },
  {
    n: '02',
    title: 'Volatility confirms risk-off',
    reading: '4.8% 7d realized · High regime',
    rule: 'Vol > 4.5% → trim the highest-beta sleeve first',
    effect: 'SOL −2 pts',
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

const MODEL_TURNOVER = '0.8×';

const DECISION_LOG = [
  {
    date: '15 Dec 2026',
    action: 'Trim risk · 15% cash',
    trigger: 'Panic 68 · vol 4.8% · breadth 16/43',
    weights: 'BTC 41 · ETH 31 · SOL 13 · Cash 15',
    latest: true,
  },
  {
    date: '08 Dec 2026',
    action: 'Hold target',
    trigger: 'Panic 41 · vol 3.6% · breadth 24/43',
    weights: 'BTC 48 · ETH 37 · SOL 15 · Cash 0',
  },
  {
    date: '01 Dec 2026',
    action: 'Rotate SOL → BTC/ETH on divergence',
    trigger: 'Panic 72 · price flat 72h · breadth 26/43',
    weights: 'BTC 48 · ETH 37 · SOL 15 · Cash 0',
  },
  {
    date: '24 Nov 2026',
    action: 'Weekly rebalance',
    trigger: 'Drift +4.1 pts · panic 38 · breadth 22/43',
    weights: 'BTC 45 · ETH 35 · SOL 20 · Cash 0',
  },
];

const SERIES_LABELS = [
  'Jun 1', 'Jun 8', 'Jun 15', 'Jun 22', 'Jun 29',
  'Jul 6', 'Jul 13', 'Jul 20', 'Jul 27',
  'Aug 3', 'Aug 10', 'Aug 17', 'Aug 24', 'Aug 31',
  'Sep 7', 'Sep 14', 'Sep 21', 'Sep 28',
  'Oct 5', 'Oct 12', 'Oct 19', 'Oct 26',
  'Nov 2', 'Nov 9', 'Nov 16', 'Nov 23', 'Nov 30',
  'Dec 7', 'Dec 14',
];

const MODEL_SERIES = [
  100, 103.8, 101.2, 105.4, 102.1, 106.8, 104.0, 108.6, 105.2, 109.8,
  106.4, 111.0, 107.2, 111.8, 105.0, 100.6, 99.3, 103.6, 100.2, 104.8,
  101.4, 106.0, 102.8, 107.2, 104.0, 108.6, 112.6, 115.2, 118.4,
];

const BTC_SERIES = [
  100, 102.6, 98.4, 101.2, 103.4, 99.8, 101.1, 104.2, 102.6, 105.1,
  107.2, 104.4, 106.5, 108.9, 104.8, 107.1, 109.8, 106.4, 110.2, 108.1,
  111.4, 113.2, 110.6, 113.8, 111.2, 114.1, 113.4, 111.6, 112.1,
];

const EQUAL_SERIES = [
  100, 101.4, 99.2, 100.6, 101.5, 100.1, 100.8, 102.1, 101.6, 102.9,
  103.8, 102.4, 103.5, 104.6, 103.2, 104.8, 105.7, 104.9, 106.3, 105.8,
  107.2, 108.1, 107.4, 108.5, 107.8, 108.9, 109.4, 109.1, 109.8,
];

const PERFORMANCE_DATA = SERIES_LABELS.map((label, i) => ({
  label,
  model: MODEL_SERIES[i],
  btc: BTC_SERIES[i],
  equal: EQUAL_SERIES[i],
  cash: Number((100 + (i * 1.1) / (SERIES_LABELS.length - 1)).toFixed(2)),
}));

const BENCHMARKS = [
  { name: 'PanicRadar model', value: 18.4, ending: 118.4, highlight: true },
  { name: 'BTC buy & hold', value: 12.1, ending: 112.1 },
  { name: 'Equal weight', value: 9.8, ending: 109.8 },
  { name: 'Cash', value: 1.1, ending: 101.1 },
];

const weeklyReturns = (series) =>
  series.slice(1).map((value, i) => value / series[i] - 1);

const maxDrawdownOf = (series) => {
  let peak = series[0];
  let worst = 0;
  for (const value of series) {
    peak = Math.max(peak, value);
    worst = Math.min(worst, value / peak - 1);
  }
  return worst;
};

const annualizedVolOf = (series) => {
  const returns = weeklyReturns(series);
  const mean = returns.reduce((sum, r) => sum + r, 0) / returns.length;
  const variance =
    returns.reduce((sum, r) => sum + (r - mean) ** 2, 0) / (returns.length - 1);
  return Math.sqrt(variance * 52);
};

const annualizedSharpeOf = (series) => {
  const returns = weeklyReturns(series);
  const mean = returns.reduce((sum, r) => sum + r, 0) / returns.length;
  const variance =
    returns.reduce((sum, r) => sum + (r - mean) ** 2, 0) / (returns.length - 1);
  return (mean / Math.sqrt(variance)) * Math.sqrt(52);
};

const formatSignedPct = (value) => {
  const pct = Math.abs(value * 100).toFixed(1);
  return `${value < 0 ? '−' : ''}${pct}%`;
};

const MODEL_STATS = {
  maxDrawdown: maxDrawdownOf(MODEL_SERIES),
  vol: annualizedVolOf(MODEL_SERIES),
  sharpe: annualizedSharpeOf(MODEL_SERIES),
};

const PERF_STATS = [
  {
    label: 'Max drawdown',
    value: formatSignedPct(MODEL_STATS.maxDrawdown),
    sub: 'weekly close basis',
  },
  {
    label: 'Realized vol',
    value: `${(MODEL_STATS.vol * 100).toFixed(1)}%`,
    sub: 'annualised',
  },
  { label: 'Sharpe', value: MODEL_STATS.sharpe.toFixed(2), sub: 'rf 0% · weekly' },
  { label: 'Turnover', value: MODEL_TURNOVER, sub: 'per month · 10 bps cost' },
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

const formatDollar = (value) => `$${value.toLocaleString('en-US')}`;

const AllocationTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null;
  const item = payload[0]?.payload;
  if (!item) return null;
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-900/95 px-3 py-2 shadow-xl">
      <div className="flex items-center gap-2 text-xs font-semibold text-slate-100">
        <span className="h-2 w-2 rounded-full" style={{ backgroundColor: item.color }} />
        {item.symbol}
      </div>
      <div className="radar-tabular mt-1 text-xs text-slate-400">
        {item.weight}% · {formatDollar(Math.round((NOTIONAL * item.weight) / 100))}
      </div>
    </div>
  );
};

const PerformanceTooltip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-900/95 p-3 shadow-xl">
      <p className="mb-2 text-xs text-slate-400">Week of {label}, 2026</p>
      <div className="space-y-1 text-xs">
        {payload.map((entry) => (
          <div key={entry.dataKey} className="flex items-center justify-between gap-5">
            <span className="flex items-center gap-1.5 text-slate-300">
              <span
                className="h-1.5 w-1.5 rounded-full"
                style={{ backgroundColor: entry.stroke }}
              />
              {entry.name}
            </span>
            <span className="radar-tabular font-semibold text-slate-100">
              {Number(entry.value).toFixed(1)}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
};

const LoadingGhost = ({ className = '' }) => (
  <span
    className={`font-mono text-xs text-slate-500 ${className}`.trim()}
    aria-hidden="true"
  >
    —
  </span>
);

const MockBanner = () => (
  <div className="flex flex-col gap-2 rounded-xl border border-amber-400/25 bg-amber-400/[0.06] px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
    <div className="flex items-start gap-2.5">
      <span className="mt-0.5 text-xs text-amber-300" aria-hidden="true">◆</span>
      <p className="text-xs leading-relaxed text-slate-300 sm:text-sm">
        <span className="font-semibold text-amber-200">Product mock — illustrative data only.</span>{' '}
        Allocations, decisions, and performance are sample figures created to evaluate this concept.
        Not live results. Not financial advice.
      </p>
    </div>
    <span className="radar-chip shrink-0 self-start px-2.5 py-1 text-[0.68rem] sm:self-center">
      <span className="radar-live-dot radar-live-dot--stale" aria-hidden="true" />
      <span className="text-amber-200">Mock preview</span>
    </span>
  </div>
);

const ModelToggleLikeHeader = () => (
  <div className="flex flex-wrap items-start justify-between gap-3">
    <div>
      <Kicker tick>Target allocation</Kicker>
      <h2 className="font-display mt-2 text-2xl font-semibold tracking-tight text-slate-50">
        Panic-conditioned risk parity
      </h2>
      <p className="mt-1 text-sm text-slate-400">
        Paper portfolio · {formatDollar(NOTIONAL)} notional · reviewed weekly
      </p>
    </div>
    <div className="flex flex-wrap items-center gap-2">
      <ToneBadge toneKey="accent" glyph={false} label="v0 · rules" />
      <span className="radar-chip px-2.5 py-1 text-xs">
        <span className="text-slate-500">next review</span>
        <span className="radar-tabular text-slate-300">22 Dec</span>
      </span>
    </div>
  </div>
);

const AllocationPanel = () => {
  const invested = ASSETS.filter((a) => a.symbol !== 'CASH').reduce((sum, a) => sum + a.weight, 0);

  return (
    <Panel accent pad="lg" className="flex flex-col">
      <ModelToggleLikeHeader />

      <div className="mt-6 grid flex-1 items-center gap-5 sm:grid-cols-[210px_1fr]">
        <div
          className="relative mx-auto h-[210px] w-[210px]"
          role="img"
          aria-label="Target allocation donut chart: BTC 41 percent, ETH 31 percent, SOL 13 percent, cash 15 percent"
        >
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={ASSETS}
                dataKey="weight"
                nameKey="symbol"
                cx="50%"
                cy="50%"
                innerRadius={66}
                outerRadius={92}
                paddingAngle={2}
                startAngle={90}
                endAngle={-270}
                stroke="none"
              >
                {ASSETS.map((asset) => (
                  <Cell key={asset.symbol} fill={asset.color} />
                ))}
              </Pie>
              <Tooltip content={<AllocationTooltip />} />
            </PieChart>
          </ResponsiveContainer>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
            <div className="text-[0.6rem] font-semibold uppercase tracking-[0.18em] text-slate-500">
              Paper NAV
            </div>
            <div className="radar-tabular mt-1 text-2xl font-semibold text-slate-50">
              {formatDollar(NOTIONAL)}
            </div>
            <div className="radar-tabular mt-1 text-[0.68rem] text-cyan-300">
              {invested}% invested
            </div>
          </div>
        </div>

        <div className="divide-y divide-slate-800/70">
          {ASSETS.map((asset) => {
            const delta = asset.weight - asset.prior;
            const deltaLabel =
              delta === 0
                ? 'unchanged'
                : `${delta > 0 ? '+' : '−'}${Math.abs(delta)} pts vs prior`;
            const deltaCls =
              delta > 0 ? 'text-slate-300' : delta < 0 ? 'text-amber-300' : 'text-slate-500';
            const dollars = Math.round((NOTIONAL * asset.weight) / 100);

            return (
              <div
                key={asset.symbol}
                className="grid grid-cols-[1fr_auto] items-center gap-3 py-2.5 first:pt-0 last:pb-0"
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
                    <span
                      className="h-2 w-2 shrink-0 rounded-full"
                      style={{ backgroundColor: asset.color }}
                      aria-hidden="true"
                    />
                    <span className="font-display text-sm font-semibold tracking-wide text-slate-100">
                      {asset.symbol}
                    </span>
                    <span className="text-xs text-slate-500">{asset.note}</span>
                  </div>
                  <div className="mt-1.5 flex items-center gap-2">
                    <div className="h-1 w-24 overflow-hidden rounded-full bg-slate-800 sm:w-28">
                      <div
                        className="h-full rounded-full"
                        style={{ width: `${asset.risk}%`, backgroundColor: asset.color }}
                      />
                    </div>
                    <span className="radar-tabular text-[0.68rem] text-slate-500">
                      risk contribution {asset.risk}%
                    </span>
                  </div>
                </div>
                <div className="text-right">
                  <div className="radar-tabular text-base font-semibold text-slate-50">
                    {asset.weight}%
                  </div>
                  <div className="radar-tabular text-[0.7rem] text-slate-400">
                    {formatDollar(dollars)}
                  </div>
                  <div className={`radar-tabular text-[0.65rem] ${deltaCls}`}>{deltaLabel}</div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-slate-800/80 pt-3 text-[0.68rem] text-slate-500">
        <span>Rebalance band ±3 pts</span>
        <span className="text-slate-700" aria-hidden="true">·</span>
        <span>0.8× monthly turnover</span>
        <span className="text-slate-700" aria-hidden="true">·</span>
        <span>Modeled 10 bps cost</span>
        <span className="text-slate-700" aria-hidden="true">·</span>
        <span>No wallet connection</span>
      </div>
    </Panel>
  );
};

const WhyPanel = () => (
  <Panel accent pad="lg" className="flex flex-col">
    <div className="flex items-start justify-between gap-3">
      <div>
        <Kicker tick>Decision explainer</Kicker>
        <div className="mt-2 text-[0.65rem] font-semibold uppercase tracking-[0.16em] text-slate-500">
          Latest rebalance · 15 Dec 2026 · 09:00 UTC
        </div>
        <h2 className="font-display mt-1 text-2xl font-semibold tracking-tight text-slate-50">
          Trim risk · hold 15% cash
        </h2>
      </div>
      <ToneBadge toneKey="warn" label="Risk-off" />
    </div>

    <p className="mt-2 text-sm leading-relaxed text-slate-400">
      The model moved from fully invested to 85% crypto exposure. Three inputs drove the change —
      and one kept the model from buying the dip.
    </p>

    <ol className="mt-5 space-y-3">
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
              <div className="radar-tabular mt-0.5 text-xs text-slate-400">{driver.reading}</div>
              <div className="mt-1 text-xs leading-relaxed text-slate-500">
                <span className="text-slate-400">Rule:</span> {driver.rule}
              </div>
            </div>
          </li>
        );
      })}
    </ol>

    <div className="mt-5 rounded-lg border border-amber-400/25 bg-amber-400/[0.06] p-3">
      <div className="flex items-center gap-2 text-[0.65rem] font-semibold uppercase tracking-[0.16em] text-amber-300">
        <span aria-hidden="true">◆</span>
        What would reverse it
      </div>
      <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
        If panic falls below 45, 7-day volatility drops under 3.5%, and at least 20 sources yield,
        the overlay releases: cash returns to 0% and weights revert to the prior 48 / 37 / 15 target.
      </p>
    </div>

    <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-800/80 pt-3">
      <ToneBadge toneKey="warn" label="Low confidence" />
      <span className="text-xs text-slate-500">16 / 43 sources yielding · 7d</span>
      <span className="text-slate-700" aria-hidden="true">·</span>
      <span className="text-xs text-slate-500">4.6m price cadence</span>
    </div>
  </Panel>
);

const InputsStrip = () => (
  <section className="radar-reveal space-y-4" style={{ animationDelay: '80ms' }}>
    <div className="flex flex-wrap items-end justify-between gap-3">
      <SectionHeader
        as="h3"
        kicker="Inputs"
        kickerTick
        title="Readings used at decision time"
        description="Timestamped inputs, never backfilled. If coverage is thin, the page says so instead of pretending the read is precise."
      />
      <span className="radar-chip px-2.5 py-1 text-xs">
        <span className="text-slate-500">snapshot</span>
        <span className="radar-tabular text-slate-300">15 Dec 2026 · 09:00 UTC</span>
      </span>
    </div>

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
                <h4 className="text-[0.7rem] font-semibold uppercase tracking-[0.18em] text-slate-400">
                  {input.label}
                </h4>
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

const TrackRecordSection = () => (
  <section className="radar-reveal space-y-4" style={{ animationDelay: '140ms' }}>
    <SectionHeader
      as="h3"
      kicker="Track record"
      kickerTick
      title="Paper performance, benchmarked honestly"
      description="An illustrative out-of-sample backtest of the rules-based model. Live paper tracking starts only after the rules are frozen — backtest and live results will never be blended."
      actions={
        <span className="radar-chip px-2.5 py-1 text-xs">
          <span className="text-slate-500">6M · weekly</span>
          <span className="text-amber-200">mock series</span>
        </span>
      }
    />

    <Panel pad="lg">
      <div className="grid gap-6 xl:grid-cols-[2fr_1fr]">
        <div className="min-w-0">
          <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-slate-400">
            {[
              ['Model portfolio', '#22d3ee', true],
              ['BTC buy & hold', '#f59e0b', false],
              ['Equal weight', '#94a3b8', false],
              ['Cash', '#475569', false],
            ].map(([name, color, primary]) => (
              <span key={name} className="inline-flex items-center gap-2">
                <span
                  className="h-[2px] w-4 rounded-full"
                  style={{
                    backgroundColor: color,
                    opacity: primary ? 1 : 0.85,
                  }}
                  aria-hidden="true"
                />
                <span className={primary ? 'text-slate-200' : ''}>{name}</span>
              </span>
            ))}
          </div>

          <div
            role="img"
            aria-label="Illustrative performance chart from June to December 2026: model portfolio up 18.4 percent, Bitcoin buy and hold up 12.1 percent, equal weight up 9.8 percent, cash up 1.1 percent"
          >
            <ResponsiveContainer width="100%" height={300}>
              <LineChart
                data={PERFORMANCE_DATA}
                margin={{ top: 10, right: 12, left: -16, bottom: 0 }}
              >
                <CartesianGrid stroke="rgba(148,163,184,0.10)" vertical={false} />
                <XAxis
                  dataKey="label"
                  tick={{ fill: '#64748b', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  minTickGap={28}
                />
                <YAxis
                  domain={[95, 122]}
                  tick={{ fill: '#64748b', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  tickCount={5}
                  tickFormatter={(value) => Number(value).toFixed(0)}
                />
                <Tooltip
                  content={<PerformanceTooltip />}
                  cursor={{ stroke: 'rgba(148,163,184,0.25)', strokeDasharray: '3 3' }}
                />
                <Line
                  type="monotone"
                  dataKey="model"
                  name="Model portfolio"
                  stroke="#22d3ee"
                  strokeWidth={2.4}
                  dot={false}
                  activeDot={{ r: 4, strokeWidth: 0, fill: '#67e8f9' }}
                />
                <Line
                  type="monotone"
                  dataKey="btc"
                  name="BTC buy & hold"
                  stroke="#f59e0b"
                  strokeWidth={1.6}
                  dot={false}
                />
                <Line
                  type="monotone"
                  dataKey="equal"
                  name="Equal weight"
                  stroke="#94a3b8"
                  strokeWidth={1.4}
                  dot={false}
                />
                <Line
                  type="monotone"
                  dataKey="cash"
                  name="Cash"
                  stroke="#475569"
                  strokeWidth={1.4}
                  strokeDasharray="4 4"
                  dot={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="flex min-w-0 flex-col gap-5">
          <div>
            <div className="flex items-center justify-between gap-2">
              <Kicker>Ending value vs benchmarks</Kicker>
              <span className="radar-tabular text-[0.68rem] text-slate-500">index · 100 = Jun 1</span>
            </div>
            <div className="mt-3 space-y-2.5">
              {BENCHMARKS.map((b) => (
                <div key={b.name} className="flex items-center gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-baseline justify-between gap-2">
                      <span
                        className={`truncate text-sm ${
                          b.highlight ? 'font-semibold text-slate-100' : 'text-slate-400'
                        }`}
                      >
                        {b.name}
                      </span>
                      <span
                        className={`radar-tabular text-sm font-semibold ${
                          b.highlight ? 'text-cyan-300' : 'text-slate-400'
                        }`}
                      >
                        {b.value > 0 ? '+' : ''}
                        {b.value.toFixed(1)}%
                      </span>
                    </div>
                    <div className="mt-1 h-1 overflow-hidden rounded-full bg-slate-800/80">
                      <div
                        className={`h-full rounded-full ${
                          b.highlight ? 'bg-cyan-400' : 'bg-slate-600'
                        }`}
                        style={{ width: `${Math.max(4, (b.value / 20) * 100)}%` }}
                      />
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            {PERF_STATS.map((stat) => (
              <div key={stat.label} className="radar-card p-3">
                <div className="text-[0.62rem] font-semibold uppercase tracking-[0.16em] text-slate-500">
                  {stat.label}
                </div>
                <div className="radar-tabular mt-1.5 text-lg font-semibold leading-none text-slate-100">
                  {stat.value}
                </div>
                <div className="mt-1 text-[0.68rem] text-slate-500">{stat.sub}</div>
              </div>
            ))}
          </div>

          <p className="border-t border-slate-800/80 pt-3 text-[0.68rem] leading-relaxed text-slate-500">
            Mock weekly series · 10 bps modeled rebalance cost on the model; benchmarks exclude
            fees and slippage · past performance does not predict future results.
          </p>
        </div>
      </div>
    </Panel>
  </section>
);

const DecisionLogSection = () => (
  <section className="radar-reveal space-y-4" style={{ animationDelay: '200ms' }}>
    <SectionHeader
      as="h3"
      kicker="Decision log"
      kickerTick
      title="Published trail, not hindsight edits"
      description="Every rebalance is stamped with the inputs that triggered it. Entries stay on the page after publication."
    />

    <Panel pad="none" className="overflow-hidden">
      <div className="hidden grid-cols-[8.5rem_1.2fr_1.2fr_1.3fr_5.5rem] gap-4 border-b border-slate-800/80 px-5 py-3 text-[0.62rem] font-semibold uppercase tracking-[0.16em] text-slate-500 lg:grid">
        <span>Date</span>
        <span>Decision</span>
        <span>Trigger at decision time</span>
        <span>Target weights after</span>
        <span className="text-right">Status</span>
      </div>
      <div className="divide-y divide-slate-800/70">
        {DECISION_LOG.map((row) => (
          <div
            key={row.date}
            className="grid gap-2 px-5 py-4 transition-colors hover:bg-slate-800/20 lg:grid-cols-[8.5rem_1.2fr_1.2fr_1.3fr_5.5rem] lg:items-center lg:gap-4"
          >
            <div className="radar-tabular text-xs text-slate-400">{row.date}</div>
            <div className="flex items-center gap-2">
              {row.latest && (
                <span className="radar-live-dot shrink-0" aria-hidden="true" />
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
            <div className="flex items-center gap-2 lg:justify-end">
              <span
                className={`rounded-full border px-2 py-0.5 text-[0.62rem] font-semibold uppercase tracking-[0.12em] ${
                  row.latest
                    ? 'border-cyan-400/40 bg-cyan-400/10 text-cyan-200'
                    : 'border-slate-600/50 bg-slate-700/20 text-slate-400'
                }`}
              >
                {row.latest ? 'Latest' : 'Published'}
              </span>
            </div>
          </div>
        ))}
      </div>
    </Panel>
  </section>
);

const PpoExplainerSection = () => (
  <section className="radar-reveal space-y-4" style={{ animationDelay: '260ms' }}>
    <SectionHeader
      as="h3"
      kicker="Research challenger"
      kickerTick
      title="Learned policy explainer"
      description="What “why did the model decide that?” could look like for a learned policy. Shown as a research preview — not connected to the live model portfolio."
      actions={
        <span className="radar-chip px-2.5 py-1 text-xs">
          <span className="text-slate-500">status</span>
          <span className="text-amber-200">not live · mock</span>
        </span>
      }
    />

    <Panel accent pad="lg">
      <div className="grid gap-6 xl:grid-cols-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <Kicker tick>Policy output</Kicker>
              <h4 className="font-display mt-1.5 text-lg font-semibold text-slate-100">
                Chosen action: HOLD BTC
              </h4>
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
                    className={`h-full rounded-full ${
                      action.selected ? 'bg-cyan-400' : 'bg-slate-600'
                    }`}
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
                      style={
                        positive
                          ? { right: '50%', width }
                          : { left: '50%', width }
                      }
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
              The current checkpoint is fixed to SPY / BND / GLD / BTC-USD and used full-series
              normalization. It must be retrained on PanicRadar’s universe with point-in-time
              preprocessing and walk-forward validation before this becomes a public allocation.
            </p>
          </div>
        </div>
      </div>
    </Panel>
  </section>
);

const GuardrailsSection = () => (
  <section className="radar-reveal" style={{ animationDelay: '320ms' }}>
    <Panel pad="md">
      <div className="grid gap-5 md:grid-cols-3">
        {[
          {
            kicker: 'Illustrative mock',
            body: 'Allocations, decisions, and performance on this page are sample data created to evaluate the product concept.',
          },
          {
            kicker: 'Paper only',
            body: 'No orders are placed and no wallet is connected. The $10,000 notional is simulated.',
          },
          {
            kicker: 'Not financial advice',
            body: 'Historical risk and backtested returns are not guarantees. Allocation models can lose money.',
          },
        ].map((item) => (
          <div key={item.kicker}>
            <Kicker tick>{item.kicker}</Kicker>
            <p className="mt-2 text-xs leading-relaxed text-slate-400">{item.body}</p>
          </div>
        ))}
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/80 pt-3 text-[0.68rem] text-slate-500">
        <span>Model Portfolio · concept mock</span>
        <span className="inline-flex items-center gap-2">
          <LoadingGhost />
          <span>No live data connected</span>
        </span>
      </div>
    </Panel>
  </section>
);

const ModelPortfolioFull = () => {
  useSEO({
    title: 'Model Portfolio — Full Mock Comparison',
    description:
      'Earlier full mock of the PanicRadar Model Portfolio concept: allocation, decision explainer, illustrative performance, decision log, and learned-policy explainer. Sample data only — not live results or financial advice.',
    url: 'https://panicradar.ai/portfolio/full',
    noindex: true,
  });

  return (
    <div className="space-y-10">
      <header className="radar-reveal space-y-4">
      <SectionHeader
        kicker="Portfolio decision science"
        kickerTick
        title="The PanicRadar Model Portfolio"
        description="A transparent paper portfolio that turns crowd stress into a target allocation — and shows the exact inputs behind every change. See what the model holds, why it moved, and how it has performed against simple benchmarks."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <span className="radar-chip px-2.5 py-1 text-xs">
              <span className="text-slate-500">notional</span>
              <span className="radar-tabular text-slate-300">$10,000</span>
            </span>
            <span className="radar-chip px-2.5 py-1 text-xs">
              <span className="radar-live-dot radar-live-dot--stale" aria-hidden="true" />
              <span className="text-amber-200">Mock preview</span>
            </span>
          </div>
        }
      />
      <MockBanner />
    </header>

    <section
      className="radar-reveal grid items-stretch gap-4 xl:grid-cols-[2fr_1fr]"
      style={{ animationDelay: '40ms' }}
      aria-label="Current model portfolio and decision explainer"
    >
      <AllocationPanel />
      <WhyPanel />
    </section>

      <InputsStrip />
      <TrackRecordSection />
      <DecisionLogSection />
      <PpoExplainerSection />
      <GuardrailsSection />
      <div className="flex justify-end">
        <Link
          to="/portfolio"
          className="text-sm text-slate-400 transition-colors hover:text-cyan-300"
        >
          ← View the simplified decision-first mock
        </Link>
      </div>
    </div>
  );
};

export default ModelPortfolioFull;
