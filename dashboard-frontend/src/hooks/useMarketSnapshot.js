import { useCallback, useEffect, useState } from 'react';
import {
  fetchDashboardSummary,
  fetchPanicScore,
  fetchRecentPosts,
  fetchSourceRankings,
  fetchTrendingSignals,
} from '../api/client';

/**
 * Load the public snapshot used by the homepage and explainer pages.
 * Each feed fails independently so one unavailable endpoint does not blank the
 * whole story. The live dashboard keeps its own load/refresh cycle.
 */
export default function useMarketSnapshot({
  includeSources = false,
  includeBriefing = false,
  includePosts = false,
} = {}) {
  const [state, setState] = useState({
    summary: null,
    panic: null,
    sources: null,
    briefing: null,
    recentPosts: null,
    loading: true,
    error: null,
  });

  const load = useCallback(async () => {
    const requests = [
      fetchDashboardSummary(),
      fetchPanicScore(),
      includeSources ? fetchSourceRankings() : Promise.resolve(null),
      includeBriefing ? fetchTrendingSignals() : Promise.resolve(null),
      includePosts ? fetchRecentPosts(30) : Promise.resolve(null),
    ];
    const results = await Promise.allSettled(requests);
    const [summary, panic, sources, briefing, recentPosts] = results;
    const coreFailed = summary.status === 'rejected' && panic.status === 'rejected';
    setState({
      summary: summary.status === 'fulfilled' ? summary.value : null,
      panic: panic.status === 'fulfilled' ? panic.value : null,
      sources: sources.status === 'fulfilled' ? sources.value : null,
      briefing: briefing.status === 'fulfilled' ? briefing.value : null,
      recentPosts: recentPosts.status === 'fulfilled' ? recentPosts.value : null,
      loading: false,
      error: coreFailed ? 'Live market data is temporarily unavailable.' : null,
    });
  }, [includeSources, includeBriefing, includePosts]);

  useEffect(() => {
    const initial = setTimeout(load, 0);
    const interval = setInterval(load, 5 * 60 * 1000);
    return () => {
      clearTimeout(initial);
      clearInterval(interval);
    };
  }, [load]);

  return { ...state, reload: load };
}
