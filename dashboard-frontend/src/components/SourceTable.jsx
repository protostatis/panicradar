import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { prettySourceName } from '../utils/format';
import { hasUniformWeights } from '../utils/marketStory';

const COLUMNS = [
  { key: 'source', label: 'Source', align: 'left' },
  { key: 'weight', label: 'Weight', align: 'right' },
  { key: 'accuracy', label: 'Observed accuracy', align: 'right' },
  { key: 'type_label', label: 'Label', align: 'center' },
  { key: 'sample_size', label: '4h samples', align: 'right' },
];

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

const isMissing = (value) => value === null || value === undefined;

const compareValues = (a, b) => {
  if (a === b) return 0;
  const aMissing = isMissing(a);
  const bMissing = isMissing(b);
  if (aMissing && bMissing) return 0;
  if (aMissing) return 1;
  if (bMissing) return -1;
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return String(a).localeCompare(String(b));
};

const SourceRow = ({ source }) => {
  const lowSample = (source.sample_size || 0) > 0 && source.sample_size < 30;
  return (
    <tr className="border-t border-slate-700/50 transition-colors hover:bg-slate-900/40">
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
};

const SourceTable = ({ sources, lastUpdated }) => {
  const [sort, setSort] = useState({ key: 'sample_size', direction: 'desc' });

  const sorted = useMemo(() => {
    const list = [...(sources || [])];
    list.sort((a, b) => {
      let av;
      let bv;
      if (sort.key === 'source') {
        av = prettySourceName(a.source);
        bv = prettySourceName(b.source);
      } else {
        av = a[sort.key];
        bv = b[sort.key];
      }
      if (sort.key === 'accuracy' || sort.key === 'sample_size') {
        // Keep unavailable/low-evidence rows at the bottom regardless of direction.
        const aMissing = isMissing(av);
        const bMissing = isMissing(bv);
        if (aMissing && bMissing) return 0;
        if (aMissing) return 1;
        if (bMissing) return -1;
      }
      const result = compareValues(av, bv);
      return sort.direction === 'asc' ? result : -result;
    });
    return list;
  }, [sources, sort]);

  if (!sources || sources.length === 0) {
    return (
      <div className="radar-panel p-6">
        <h3 className="text-lg font-semibold text-slate-200 mb-4">Source evidence</h3>
        <p className="text-slate-500">No source data available</p>
      </div>
    );
  }

  const observed = sorted.filter((source) => (source.sample_size || 0) > 0);
  const zeroSample = sorted.filter((source) => (source.sample_size || 0) <= 0);
  const uniform = hasUniformWeights({ sources });
  const observedCount = observed.length;

  const toggleSort = (key) => {
    setSort((current) => ({
      key,
      direction: current.key === key && current.direction === 'desc' ? 'asc' : 'desc',
    }));
  };

  const renderTable = (rows) => (
    <div>
      <p className="mb-2 text-xs text-slate-500 sm:hidden">
        Swipe table horizontally to view accuracy, label, and 4h samples →
      </p>
      <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-sm">
        <caption className="sr-only">
          Crypto sentiment sources with published weight, historical accuracy, label, and evaluated 4h outcome sample size
        </caption>
        <thead>
          <tr className="border-b border-slate-700/70">
            {COLUMNS.map((column) => {
              const isActive = sort.key === column.key;
              const ariaSort = isActive
                ? sort.direction === 'asc'
                  ? 'ascending'
                  : 'descending'
                : 'none';
              return (
                <th
                  key={column.key}
                  scope="col"
                  aria-sort={ariaSort}
                  className={`px-3 py-2 font-medium text-slate-400 ${
                    column.align === 'right'
                      ? 'text-right'
                      : column.align === 'center'
                        ? 'text-center'
                        : 'text-left'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => toggleSort(column.key)}
                    className={`inline-flex items-center gap-1 rounded transition-colors hover:text-slate-200 ${
                      column.align === 'right' ? 'flex-row-reverse' : ''
                    }`}
                  >
                    {column.label}
                    <span
                      aria-hidden="true"
                      className={isActive ? 'text-cyan-300' : 'text-slate-600'}
                    >
                      {isActive ? (sort.direction === 'asc' ? '↑' : '↓') : '↕'}
                    </span>
                  </button>
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((source) => (
            <SourceRow key={source.source} source={source} />
          ))}
        </tbody>
      </table>
      </div>
    </div>
  );

  return (
    <div className="radar-panel p-5 sm:p-6">
      <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="text-lg font-semibold text-slate-200">Tracked communities</h2>
          <p className="mt-1 text-xs leading-relaxed text-slate-500">
            {sources.length} tracked sources · {observedCount} with evaluated 4h outcome samples. Accuracy is historical alignment with later price moves.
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
          Read the ranking and labels as provisional while evidence accumulates. The source weights do not yet distinguish between communities; accuracy and sample count are the more informative fields here. <Link to="/learn/reading-crypto-sentiment" className="radar-link text-cyan-300 underline decoration-cyan-400/40 underline-offset-2 hover:text-cyan-200">How to read source evidence</Link>.
        </div>
      )}

      {observed.length > 0 ? (
        renderTable(observed)
      ) : (
        <p className="rounded-xl border border-dashed border-slate-800 p-4 text-sm text-slate-400">
          No source has an evaluated 4h outcome sample yet.
        </p>
      )}

      {zeroSample.length > 0 && (
        <details className="group mt-4 border-t border-slate-800 pt-3">
          <summary className="radar-link cursor-pointer list-none text-xs font-medium text-slate-400 transition-colors hover:text-slate-200 [&::-webkit-details-marker]:hidden">
            Show {zeroSample.length} {zeroSample.length === 1 ? 'source' : 'sources'} with no evaluated 4h samples
            <span aria-hidden="true" className="text-sm font-normal leading-none transition-transform group-open:rotate-45">+</span>
          </summary>
          <div className="mt-3 opacity-80">{renderTable(zeroSample)}</div>
        </details>
      )}

      <p className="mt-4 border-t border-slate-800 pt-3 text-xs leading-relaxed text-slate-500">
        “Low” marks fewer than 30 evaluated 4h outcome samples. Small samples can swing sharply. Momentum and contrarian labels describe historical direction and are not predictions.
      </p>
    </div>
  );
};

export default SourceTable;
