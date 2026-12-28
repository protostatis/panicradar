import { useEffect, useState } from 'react';
import { Kicker, Panel, ToneBadge } from '../ui';
import { formatForwardWeight, parseForwardPaper } from '../../utils/forwardPaper';

const shortHash = (value) =>
  typeof value === 'string' && value.length > 16 ? `${value.slice(0, 12)}…` : value;

const shortDate = (iso) => (typeof iso === 'string' && iso.length >= 10 ? iso.slice(0, 10) : iso);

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
              Recorded before each 7-day return window opens. Appended outcomes are evaluated after
              the window closes; historical replay simulations are never backfilled here.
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

        <div className="mt-5 overflow-x-auto">
          <table className="w-full min-w-[700px] text-left text-xs sm:text-sm">
            <thead className="text-xs uppercase text-slate-500">
              <tr>
                {[
                  'Decision / published',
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
              {data.decisions
                .slice()
                .reverse()
                .map((d) => (
                  <tr key={d.decision_id} className="border-t border-slate-800/80">
                    <td className="p-2 text-slate-300">
                      <span className="font-mono text-xs text-slate-200" title={d.decision_id}>
                        {shortHash(d.decision_id)}
                      </span>
                      <div className="radar-tabular text-xs text-slate-500">{d.published_at}</div>
                    </td>
                    <td className="radar-tabular p-2 text-slate-300">
                      {shortDate(d.window_start)} → {shortDate(d.window_end)}
                      <div className="text-xs text-slate-500">{d.model_version}</div>
                    </td>
                    <td className="radar-tabular p-2 text-slate-200">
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
                              {e.recorded_at}: {e.status}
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
