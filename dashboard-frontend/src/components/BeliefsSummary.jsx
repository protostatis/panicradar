import { Link } from 'react-router-dom';
import Panel from './ui/Panel';
import ToneBadge from './ui/ToneBadge';
import { prettySourceName } from '../utils/format';

const BeliefsSummary = ({ beliefs, lastUpdate }) => {
  if (!beliefs || beliefs.length === 0) return null;
  const withEvidence = beliefs.filter((b) => b.total_crawls >= 20);
  const higher = withEvidence
    .filter((b) => b.type_label === 'Momentum')
    .sort((a, b) => (b.accuracy || 0) - (a.accuracy || 0))
    .slice(0, 3);
  const lower = withEvidence
    .filter((b) => b.type_label === 'Contrarian')
    .sort((a, b) => (a.accuracy || 1) - (b.accuracy || 1))
    .slice(0, 3);

  const SourceRow = ({ belief }) => (
    <div className="flex items-center justify-between gap-3 rounded-lg border border-slate-700/50 bg-slate-900/50 px-3 py-2">
      <span className="truncate text-sm font-medium text-slate-200">{prettySourceName(belief.source)}</span>
      <span className="flex shrink-0 items-baseline gap-2">
        <span className="text-[0.68rem] text-slate-500">{belief.total_crawls?.toLocaleString()} posts</span>
        <span className="radar-tabular text-sm font-semibold text-slate-200">
          {belief.accuracy !== null ? `${(belief.accuracy * 100).toFixed(1)}%` : 'N/A'}
        </span>
      </span>
    </div>
  );

  return (
    <Panel pad="md">
      <div className="mb-2 flex items-center justify-between gap-3">
        <h3 className="text-base font-semibold text-slate-100">Observed source accuracy</h3>
        <Link to="/beliefs" className="text-sm text-cyan-300 transition-colors hover:text-cyan-200">
          View all →
        </Link>
      </div>
      <p className="mb-4 text-xs leading-relaxed text-slate-500">
        Historical alignment between a source’s sentiment and later price movement. Accuracy percentages are descriptive and can be noisy.
      </p>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div>
          <div className="mb-2"><ToneBadge toneKey="bull" label="Higher observed accuracy" glyph={false} /></div>
          <div className="space-y-2">
            {higher.length > 0 ? higher.map((b) => <SourceRow key={b.source} belief={b} />) : (
              <p className="text-sm text-slate-500">No source currently meets the criteria.</p>
            )}
          </div>
        </div>
        <div>
          <div className="mb-2"><ToneBadge toneKey="bear" label="Lower observed accuracy" glyph={false} /></div>
          <div className="space-y-2">
            {lower.length > 0 ? lower.map((b) => <SourceRow key={b.source} belief={b} />) : (
              <p className="text-sm text-slate-500">No source currently meets the contrarian criteria.</p>
            )}
          </div>
        </div>
      </div>
      <div className="mt-4 flex flex-wrap gap-x-4 gap-y-1 border-t border-slate-800 pt-4 text-xs text-slate-500">
        <span><span className="text-slate-300">{withEvidence.length}</span> sources with at least 20 posts</span>
        <span><span className="text-green-300">{beliefs.filter((b) => b.type_label === 'Momentum').length}</span> labeled momentum</span>
        <span><span className="text-red-300">{beliefs.filter((b) => b.type_label === 'Contrarian').length}</span> labeled contrarian</span>
        {lastUpdate && <span className="sm:ml-auto">Updated: <span className="radar-tabular text-slate-400">{new Date(lastUpdate).toLocaleDateString()}</span></span>}
      </div>
      <p className="mt-3 text-xs leading-relaxed text-slate-500">
        Labels are provisional while evidence accumulates. See the source table for sample counts and current weight status.
      </p>
    </Panel>
  );
};

export default BeliefsSummary;
