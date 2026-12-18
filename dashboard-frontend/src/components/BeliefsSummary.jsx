import { Link } from 'react-router-dom';
import Panel from './ui/Panel';
import { prettySourceName } from '../utils/format';

const SourceRow = ({ belief }) => (
  <li className="flex items-baseline justify-between gap-4 py-2.5">
    <span className="truncate text-sm text-slate-200">{prettySourceName(belief.source)}</span>
    <span className="flex shrink-0 items-baseline gap-2">
      <span className="text-xs text-slate-400">{belief.total_crawls?.toLocaleString()} collected posts</span>
      <span className="radar-tabular text-sm font-medium text-slate-100">
        {belief.accuracy !== null ? `${(belief.accuracy * 100).toFixed(1)}%` : '—'}
      </span>
    </span>
  </li>
);

const BeliefsSummary = ({ beliefs, lastUpdate }) => {
  if (!beliefs || beliefs.length === 0) return null;
  const withEvidence = beliefs.filter((belief) => belief.total_crawls >= 20);
  const higher = withEvidence
    .filter((belief) => belief.type_label === 'Momentum')
    .sort((a, b) => (b.accuracy || 0) - (a.accuracy || 0))
    .slice(0, 3);
  const lower = withEvidence
    .filter((belief) => belief.type_label === 'Contrarian')
    .sort((a, b) => (a.accuracy || 1) - (b.accuracy || 1))
    .slice(0, 3);

  return (
    <Panel pad="md">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h3 className="font-display text-lg font-semibold text-slate-100">Observed source accuracy</h3>
          <p className="mt-1.5 max-w-2xl text-xs leading-relaxed text-slate-400">
            Historical alignment between a source’s sentiment and later price movement. Accuracy uses evaluated 4h outcome samples; the collected-post count shows discussion volume. Percentages are descriptive and can be noisy.
          </p>
        </div>
        <Link to="/beliefs" className="radar-link shrink-0 text-sm font-medium text-cyan-300 transition-colors hover:text-cyan-200">
          View all →
        </Link>
      </div>

      <div className={`mt-5 grid gap-8 ${lower.length > 0 ? 'md:grid-cols-2' : ''}`}>
        <div>
          <div className="flex items-center justify-between border-b border-slate-800/80 pb-2">
            <span className="text-xs font-medium text-slate-400">Higher observed accuracy</span>
            <span className="text-[0.65rem] text-slate-400">Top 3 with ≥20 collected posts</span>
          </div>
          {higher.length > 0 ? (
            <ul className="divide-y divide-slate-800/60">
              {higher.map((belief) => <SourceRow key={belief.source} belief={belief} />)}
            </ul>
          ) : (
            <p className="py-4 text-sm text-slate-400">No source currently meets the criteria.</p>
          )}
        </div>

        {lower.length > 0 && (
          <div>
            <div className="flex items-center justify-between border-b border-slate-800/80 pb-2">
              <span className="text-xs font-medium text-slate-400">Lower observed accuracy</span>
              <span className="text-[0.65rem] text-slate-400">Top 3 with ≥20 collected posts</span>
            </div>
            <ul className="divide-y divide-slate-800/60">
              {lower.map((belief) => <SourceRow key={belief.source} belief={belief} />)}
            </ul>
          </div>
        )}
      </div>

      <div className="mt-5 flex flex-wrap gap-x-5 gap-y-1 border-t border-slate-800/80 pt-3 text-xs text-slate-400">
        <span><span className="text-slate-300">{withEvidence.length}</span> sources with at least 20 collected posts</span>
        <span><span className="text-green-300">{beliefs.filter((belief) => belief.type_label === 'Momentum').length}</span> labeled momentum</span>
        <span><span className="text-red-300">{beliefs.filter((belief) => belief.type_label === 'Contrarian').length}</span> labeled contrarian</span>
        {lastUpdate && (
          <span className="sm:ml-auto">
            Updated <span className="radar-tabular text-slate-400">{new Date(lastUpdate).toLocaleDateString()}</span>
          </span>
        )}
      </div>
      <p className="mt-2.5 text-xs leading-relaxed text-slate-400">
        Labels are provisional while evidence accumulates. See the source table for sample counts and current weight status.
      </p>
    </Panel>
  );
};

export default BeliefsSummary;
