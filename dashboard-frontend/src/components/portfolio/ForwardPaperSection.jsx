import { useEffect, useState } from 'react';
import { Panel, SectionHeader } from '../ui';
import { formatForwardWeight, parseForwardPaper } from '../../utils/forwardPaper';

export default function ForwardPaperSection() {
  const [state, setState] = useState({ loading: true, data: null });
  useEffect(() => {
    let active = true;
    fetch('/api/portfolio/forward').then((r) => { if (!r.ok) throw new Error('Request failed'); return r.json(); })
      .then((body) => { if (active) setState({ loading: false, data: parseForwardPaper(body) }); })
      .catch(() => { if (active) setState({ loading: false, data: null }); });
    return () => { active = false; };
  }, []);
  const data = state.data;
  return <section className="mt-8" aria-labelledby="forward-paper-heading">
    <SectionHeader title="Forward paper" subtitle="Separately tracked published decisions and appended outcomes." />
    <Panel className="mt-4 p-5">
      <h2 id="forward-paper-heading" className="sr-only">Forward paper results</h2>
      <p className="mb-4 text-sm text-cyan-200">Research-only paper record. Not a live signal, investment advice, or an order.</p>
      {state.loading ? <p role="status" className="text-slate-400">Loading forward-paper records…</p> : !data || data.status === 'unavailable' ? <p role="status" className="text-slate-400">Forward-paper records are unavailable. Historical replay results are not mixed in.</p> : data.status === 'empty' ? <p role="status" className="text-slate-400">No forward-paper decisions have been published yet; historical replay results are not mixed in.</p> : <>
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">{['decisions','pending','realized','unavailable'].map((key) => <div key={key} className="rounded-lg border border-slate-700 bg-slate-900/60 p-3"><dt className="text-xs capitalize text-slate-400">{key}</dt><dd className="mt-1 text-xl font-semibold text-cyan-200">{data.summary[key]}</dd></div>)}</dl>
        <div className="mt-5 overflow-x-auto"><table className="w-full min-w-[700px] text-left text-sm"><thead className="text-xs uppercase text-slate-500"><tr>{['Decision / date','Model / run','BTC / ETH / USD','Status','Outcomes'].map(x=><th key={x} className="p-2">{x}</th>)}</tr></thead><tbody>{data.decisions.map((d)=><tr key={d.decision_id} className="border-t border-slate-800"><td className="p-2 text-slate-300">{d.decision_id}<br/>{d.published_at}</td><td className="p-2 text-slate-300">{d.model_version}<br/>{d.run_id}</td><td className="p-2 text-slate-300">{['BTC','ETH','USD'].map(k=>`${k} ${formatForwardWeight(d.weights[k])}`).join(' · ')}</td><td className="p-2 capitalize text-cyan-200">{d.status}{d.status === 'realized' && d.current_outcome?.portfolio_net != null ? ` · net ${(d.current_outcome.portfolio_net * 100).toFixed(2)}%` : ''}{d.status === 'realized' && d.current_outcome?.benchmark_return != null ? ` / benchmark ${(d.current_outcome.benchmark_return * 100).toFixed(2)}%` : ''}</td><td className="p-2 text-slate-400">{d.outcomes.length} event(s){d.outcomes.map(e=><div key={e.event_id}>{e.recorded_at}: {e.status}{e.reason ? ` — ${e.reason}` : ''}</div>)}</td></tr>)}</tbody></table></div>
      </>}
    </Panel>
  </section>;
}
