import { useEffect, useState } from 'react';
import { Panel, SectionHeader } from '../ui';
import { parseWeeklyDiagnostics } from '../../utils/weeklyDiagnostics';
import RecordedDiagnosticsPanel from './RecordedDiagnosticsPanel';

export default function WeeklyInferenceSection() {
  const [state, setState] = useState({ loading: true, data: null });
  useEffect(() => {
    let active = true;
    fetch('/api/portfolio/weekly-diagnostics')
      .then((response) => {
        if (!response.ok) throw new Error(`Request failed: ${response.status}`);
        return response.json();
      })
      .then((body) => {
        if (active) setState({ loading: false, data: parseWeeklyDiagnostics(body) });
      })
      .catch(() => {
        if (active) setState({ loading: false, data: null });
      });
    return () => {
      active = false;
    };
  }, []);

  const data = state.data;
  return (
    <section className="mt-8" aria-labelledby="weekly-inference-heading">
      <SectionHeader
        title="Weekly paper inference"
        subtitle="Private scheduled Macro Allocator snapshots from the M2 store, separate from historical replay results."
      />
      <Panel className="mt-4 p-5">
        <h2 id="weekly-inference-heading" className="sr-only">
          Weekly paper inference
        </h2>
        <p className="mb-4 text-sm text-cyan-200">
          Research-only weekly paper inference. Not a live signal, investment advice, or an
          order; historical replay and forward records are not mixed in.
        </p>
        {state.loading ? (
          <p role="status" className="text-slate-400">
            Loading latest weekly inference evidence…
          </p>
        ) : !data || data.status === 'unavailable' ? (
          <p role="status" className="text-slate-400">
            No valid weekly inference snapshot is available yet.
          </p>
        ) : (
          <>
            {data.status === 'stale' && (
              <p role="status" className="mb-4 rounded-lg border border-amber-400/25 bg-amber-400/[0.06] p-3 text-sm text-amber-200">
                The latest weekly snapshot is stale ({data.stale_reason}); its original decision
                date and recorded values remain visible.
              </p>
            )}
            <p className="mb-3 text-xs text-slate-400">
              Run <code>{data.run_id}</code> · model version <code>{data.model_version}</code>
            </p>
            <RecordedDiagnosticsPanel
              diagnostics={data.diagnostics}
              evidenceLabel="Weekly inference evidence"
            />
          </>
        )}
      </Panel>
    </section>
  );
}
