import { useEffect, useState } from 'react';
import { Kicker, Panel, ToneBadge } from '../ui';
import { formatForwardWeight, parseForwardPaper } from '../../utils/forwardPaper';

const shortHash = (value) =>
  typeof value === 'string' && value.length > 16 ? `${value.slice(0, 12)}…` : value;

const shortDate = (iso) => (typeof iso === 'string' && iso.length >= 10 ? iso.slice(0, 10) : iso);

const formatUtcCompact = (iso) => {
  if (typeof iso !== 'string') return iso;
  const match = iso.match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/);
  return match ? `${match[1]} ${match[2]} UTC` : iso;
};

export default function ForwardPaperSection() {
  const [state, setState] = useState({ loading: true, data: null });
  useEffect(() => {
    let active = true;
    fetch('/api/portfolio/forward')
      .then((r) => {
        if (!r.ok) throw new Error('Request failed');
        return r.json();
      })
      .then((body) => {
        if (active) setState({ loading: false, data: parseForwardPaper(body) });
      })
      .catch(() => {
        if (active) setState({ loading: false, data: null });
      });
    return () => {
      active = false;
    };
  }, []);
  const data = state.data;
  const isCompact =
    state.loading || !data || data.status === 'unavailable' || data.status === 'empty';
  if (isCompact) {
    const message = state.loading
      ? 'Forward paper ledger: loading published records… Historical replay simulations are not mixed in.'
      : !data || data.status === 'unavailable'
        ? 'Forward paper ledger: unavailable — 0 verified live records shown. Historical replay simulations are not mixed in.'
        : 'Forward paper ledger: 0 published decisions yet — historical replay simulations are not mixed in.';
    return (
      <section aria-labelledby="forward-paper-heading">
        <h2 id="forward-paper-heading" className="sr-only">
          Forward paper results
        </h2>
        <p
          role="status"
          className="rounded-lg border border-slate-800/80 bg-slate-900/40 px-4 py-2.5 text-xs leading-relaxed text-slate-400"
        >
          {message}
        </p>
      </section>
    );
  }

  const orderedDecisions = data.decisions.slice().reverse();

  return (
    <section aria-labelledby="forward-paper-heading">
      <Panel pad="lg">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <Kicker tick>Immutable forward paper ledger</Kicker>
            <h2
              id="forward-paper-heading"
              className="font-display mt-2 text-lg font-semibold tracking-tight text-slate-50"
            >
              Published forward decisions &amp; outcomes
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              Each Friday 00:10 UTC weekly inference is published at least 24 hours before the
              following Friday&rsquo;s 7-day return window opens. Realized outcomes append after
              window close; historical replay simulations are never backfilled here.
            </p>
          </div>
          <ToneBadge
            toneKey="neutral"
            label={`${data.summary.decisions} published · ${data.summary.realized} realized`}
          />
        </div>

        <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {['decisions', 'pending', 'realized', 'unavailable'].map((key) => (
            <div
              key={key}
              className="rounded-lg border border-slate-800/90 bg-slate-950/40 p-3"
            >
              <dt className="text-xs capitalize text-slate-400">{key}</dt>
              <dd className="radar-tabular mt-1 text-xl font-semibold text-cyan-200">
                {data.summary[key]}
              </dd>
            </div>
          ))}
        </dl>

        {/* Mobile stacked cards (< md) so weights, status, and outcomes stay visible without horizontal scrolling */}
        <div className="mt-5 space-y-3 md:hidden">
          {orderedDecisions.map((d) => (
            <article
              key={d.decision_id}
              className="space-y-3 rounded-lg border border-slate-800/90 bg-slate-950/40 p-4 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="radar-tabular whitespace-nowrap font-semibold text-slate-100">
                  {shortDate(d.window_start)} → {shortDate(d.window_end)}
                </span>
                <span className="rounded-full border border-cyan-400/25 bg-cyan-400/10 px-2.5 py-0.5 text-[0.7rem] font-medium capitalize text-cyan-200">
                  {d.status}
                  {d.status === 'realized' && d.current_outcome?.portfolio_net != null
                    ? ` · net ${(d.current_outcome.portfolio_net * 100).toFixed(2)}%`
                    : ''}
                </span>
              </div>

              <div className="grid grid-cols-3 gap-2">
                {['BTC', 'ETH', 'USD'].map((asset) => (
                  <div
                    key={asset}
                    className="rounded border border-slate-800/80 bg-slate-900/60 px-2.5 py-1.5"
                  >
                    <div className="text-[0.65rem] text-slate-500">{asset}</div>
                    <div className="radar-tabular mt-0.5 text-sm font-semibold text-slate-100">
                      {formatForwardWeight(d.weights[asset])}
                    </div>
                  </div>
                ))}
              </div>

              <dl className="space-y-1.5 border-t border-slate-800/70 pt-2.5 text-[0.72rem]">
                <div className="flex flex-wrap justify-between gap-2">
                  <dt className="text-slate-500">Run ID</dt>
                  <dd className="font-mono text-cyan-300" title={d.run_id}>
                    {shortHash(d.run_id)}
                  </dd>
                </div>
                <div className="flex flex-wrap justify-between gap-2">
                  <dt className="text-slate-500">Decision ID</dt>
                  <dd className="font-mono text-slate-300" title={d.decision_id}>
                    {shortHash(d.decision_id)}
                  </dd>
                </div>
                <div className="flex flex-wrap justify-between gap-2">
                  <dt className="text-slate-500">Published</dt>
                  <dd className="radar-tabular whitespace-nowrap text-slate-300">
                    {formatUtcCompact(d.published_at)}
                  </dd>
                </div>
                <div className="flex flex-wrap justify-between gap-2">
                  <dt className="text-slate-500">Outcomes</dt>
                  <dd className="text-right text-slate-400">
                    {d.outcomes.length === 0
                      ? 'Open window (not yet closed)'
                      : `${d.outcomes.length} event(s)`}
                  </dd>
                </div>
              </dl>
            </article>
          ))}
        </div>

        {/* Desktop table (md+) */}
        <div className="mt-5 hidden overflow-x-auto md:block">
          <table className="w-full min-w-[700px] text-left text-xs sm:text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                {[
                  'Decision / run',
                  'Return window (UTC)',
                  'BTC / ETH / USD',
                  'Status',
                  'Outcomes',
                ].map((heading) => (
                  <th key={heading} className="p-2 font-medium">
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {orderedDecisions.map((d) => (
                <tr key={d.decision_id} className="border-t border-slate-800/80">
                  <td className="p-2 text-slate-300">
                    <span className="font-mono text-xs text-slate-200" title={d.decision_id}>
                      {shortHash(d.decision_id)}
                    </span>
                    <div className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-slate-500">
                      <span className="font-mono text-cyan-300/90" title={d.run_id}>
                        run {shortHash(d.run_id)}
                      </span>
                      <span className="radar-tabular whitespace-nowrap">
                        · {formatUtcCompact(d.published_at)}
                      </span>
                    </div>
                  </td>
                  <td className="radar-tabular whitespace-nowrap p-2 text-slate-300">
                    {shortDate(d.window_start)} → {shortDate(d.window_end)}
                    <div className="text-xs text-slate-500">{d.model_version}</div>
                  </td>
                  <td className="radar-tabular whitespace-nowrap p-2 text-slate-200">
                    {['BTC', 'ETH', 'USD']
                      .map((k) => `${k} ${formatForwardWeight(d.weights[k])}`)
                      .join(' · ')}
                  </td>
                  <td className="p-2 capitalize text-cyan-200">
                    {d.status}
                    {d.status === 'realized' && d.current_outcome?.portfolio_net != null
                      ? ` · net ${(d.current_outcome.portfolio_net * 100).toFixed(2)}%`
                      : ''}
                    {d.status === 'realized' && d.current_outcome?.benchmark_return != null
                      ? ` / benchmark ${(d.current_outcome.benchmark_return * 100).toFixed(2)}%`
                      : ''}
                  </td>
                  <td className="p-2 text-slate-400">
                    {d.outcomes.length === 0 ? (
                      <span>Open window (not yet closed)</span>
                    ) : (
                      <>
                        {d.outcomes.length} event(s)
                        {d.outcomes.map((e) => (
                          <div key={e.event_id} className="text-xs">
                            <span className="radar-tabular whitespace-nowrap">{e.recorded_at}</span>
                            : {e.status}
                            {e.reason ? ` — ${e.reason}` : ''}
                          </div>
                        ))}
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
    </section>
  );
}
