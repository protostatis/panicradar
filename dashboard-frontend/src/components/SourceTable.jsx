import { Link } from 'react-router-dom';
import { prettySourceName } from '../utils/format';
import { hasUniformWeights } from '../utils/marketStory';

const SourceTable = ({ sources, lastUpdated }) => {
  const getTypeColor = (type) => {
    switch (type) {
      case 'Momentum':
        return 'text-green-400 bg-green-900/30';
      case 'Contrarian':
        return 'text-orange-400 bg-orange-900/30';
      default:
        return 'text-slate-400 bg-slate-700/50';
    }
  };

  if (!sources || sources.length === 0) {
    return (
      <div className="radar-panel p-6">
        <h3 className="text-lg font-semibold text-slate-200 mb-4">Source evidence</h3>
        <p className="text-slate-500">No source data available</p>
      </div>
    );
  }

  const uniform = hasUniformWeights({ sources });
  const observedCount = sources.filter((source) => (source.sample_size || 0) > 0).length;

  return (
    <div className="radar-panel p-5 sm:p-6">
      <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="text-lg font-semibold text-slate-200">Source evidence</h2>
          <p className="mt-1 text-xs leading-relaxed text-slate-500">
            {sources.length} tracked sources · {observedCount} with recorded outcome samples. Accuracy is historical alignment with later price moves.
          </p>
        </div>
        {lastUpdated && (
          <span className="shrink-0 text-xs text-slate-500">
            Weights updated: {new Date(lastUpdated).toLocaleString()}
          </span>
        )}
      </div>

      {uniform && (
        <div className="mb-5 rounded-xl border border-amber-400/30 bg-amber-400/[0.06] p-4 text-sm leading-relaxed text-amber-100" role="note">
          <strong className="font-semibold text-amber-300">Weights are currently tied across all listed sources.</strong>{' '}
          Read the ranking and labels as provisional while evidence accumulates. The source weights do not yet distinguish between communities; accuracy and sample count are the more informative fields here. <Link to="/learn/reading-crypto-sentiment" className="text-cyan-300 underline decoration-cyan-400/40 underline-offset-2 hover:text-cyan-200">How to read source evidence</Link>.
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-sm">
          <caption className="sr-only">
            Crypto sentiment sources with published weight, historical accuracy, label, and outcome sample size
          </caption>
          <thead>
            <tr className="border-b border-slate-700/70">
              <th scope="col" className="px-3 py-2 text-left font-medium text-slate-400">Source</th>
              <th scope="col" className="px-3 py-2 text-right font-medium text-slate-400">Weight</th>
              <th scope="col" className="px-3 py-2 text-right font-medium text-slate-400">Observed accuracy</th>
              <th scope="col" className="px-3 py-2 text-center font-medium text-slate-400">Label</th>
              <th scope="col" className="px-3 py-2 text-right font-medium text-slate-400">Samples</th>
            </tr>
          </thead>
          <tbody>
            {sources.map((source, index) => {
              const lowSample = (source.sample_size || 0) > 0 && source.sample_size < 30;
              return (
                <tr key={source.source} className={`border-b border-slate-700/50 ${index % 2 === 0 ? 'bg-slate-900/30' : ''}`}>
                  <td className="px-3 py-2.5 text-slate-300">{prettySourceName(source.source)}</td>
                  <td className="radar-tabular px-3 py-2.5 text-right text-slate-400">{source.weight.toFixed(4)}</td>
                  <td className="radar-tabular px-3 py-2.5 text-right text-slate-300">
                    {source.accuracy !== null && source.accuracy !== undefined
                      ? `${(source.accuracy * 100).toFixed(1)}%`
                      : 'Unavailable'}
                  </td>
                  <td className="px-3 py-2.5 text-center">
                    <span className={`rounded px-2 py-1 text-xs font-medium ${getTypeColor(source.type_label)}`}>
                      {source.type_label}
                    </span>
                  </td>
                  <td className="radar-tabular px-3 py-2.5 text-right text-slate-400">
                    {(source.sample_size || 0).toLocaleString()}
                    {lowSample && <span className="ml-2 text-[0.65rem] uppercase tracking-wide text-amber-400">low</span>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-4 border-t border-slate-800 pt-3 text-xs leading-relaxed text-slate-500">
        “Low” marks fewer than 30 recorded outcome samples. Small samples can swing sharply. Momentum and contrarian labels describe historical direction and are not predictions.
      </p>
    </div>
  );
};

export default SourceTable;
