import { useState, useEffect, useCallback } from 'react';
import { Link } from 'react-router-dom';
import SourceTable from '../components/SourceTable';
import LoadingSpinner from '../components/LoadingSpinner';
import ErrorMessage from '../components/ErrorMessage';
import SectionHeader from '../components/ui/SectionHeader';
import { fetchSourceRankings } from '../api/client';
import useRouteSEO from '../hooks/useRouteSEO';

const Sources = () => {
  useRouteSEO('/sources');
  const [sources, setSources] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const data = await fetchSourceRankings();
      setSources(data);
    } catch (err) {
      console.error('Failed to load source rankings:', err);
      setError('Failed to load source rankings. Please try again.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  if (loading) {
    return <LoadingSpinner message="Loading source rankings..." />;
  }

  if (error) {
    return <ErrorMessage message={error} onRetry={loadData} />;
  }

  return (
    <div className="space-y-8">
      <SectionHeader
        as="h1"
        kicker="Source evidence"
        kickerTick
        title="Which sources show up—and how much evidence we have"
        description="A transparent view of tracked crypto discussion sources, their historical alignment with later price moves, and the number of evaluated 4h outcome samples. Treat this as provisional evidence, not a leaderboard of guaranteed predictors."
      />

      <SourceTable sources={sources?.sources || []} lastUpdated={sources?.last_updated} />

      <div className="radar-panel p-6 sm:p-8">
        <h2 className="font-display text-xl font-semibold text-slate-100">How to read these fields</h2>
        <div className="mt-5 grid gap-6 md:grid-cols-2">
          <div>
            <h3 className="text-base font-semibold text-slate-200">Weight</h3>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-400">
              The influence a source can have on aggregate sentiment. When weights are tied at the floor, the model is not yet distinguishing between sources; that status is flagged above instead of being presented as a learned ranking.
            </p>
          </div>
          <div>
            <h3 className="text-base font-semibold text-slate-200">Observed accuracy</h3>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-400">
              The share of recorded outcomes where the source&apos;s sentiment direction matched a later 4-hour price move. It is a historical observation, not certainty about the next move, and small samples can swing sharply.
            </p>
          </div>
          <div>
            <h3 className="text-base font-semibold text-slate-200">Label</h3>
            <ul className="mt-1.5 space-y-1.5 text-sm text-slate-400">
              <li><span className="text-green-300">▲ Momentum</span>: observed sentiment leaned in the same direction as later price moves.</li>
              <li><span className="text-orange-300">▼ Contrarian</span>: observed sentiment leaned opposite to later price moves; the display can invert it.</li>
              <li><span className="text-slate-300">▬ Neutral</span>: little evidence, around 50%, or insufficient data.</li>
            </ul>
          </div>
          <div>
            <h3 className="text-base font-semibold text-slate-200">4h outcome samples</h3>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-400">
              The number of evaluated 4-hour outcome samples behind the accuracy value. This is different from collected posts on the dashboard: a source may collect many posts while only a few reach an evaluated outcome. We mark fewer than 30 samples as “low”. No result with a small sample should be treated as settled.
            </p>
          </div>
        </div>
        <p className="mt-6 border-t border-slate-800 pt-4 text-sm text-slate-400">
          Read the audit behind these limits in <Link to="/blog/measuring-ourselves" className="radar-link text-cyan-300 hover:text-cyan-200">our research log</Link>, or learn <Link to="/learn/reading-crypto-sentiment" className="radar-link text-cyan-300 hover:text-cyan-200">how to interpret source accuracy</Link>.
        </p>
      </div>
    </div>
  );
};

export default Sources;
