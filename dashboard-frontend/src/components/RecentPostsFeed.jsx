import { useState, useEffect, useCallback, useRef } from 'react';
import { fetchRecentPosts } from '../api/client';

const formatTimeAgo = (dateStr) => {
  const hasTimezone = dateStr.includes('Z') || /[+-]\d{2}:\d{2}$/.test(dateStr);
  const date = new Date(hasTimezone ? dateStr : `${dateStr}Z`);
  const diffMins = Math.max(0, Math.floor((Date.now() - date.getTime()) / 60000));
  if (diffMins < 1) return 'just now';
  if (diffMins < 60) return `${diffMins}m ago`;
  const diffHours = Math.floor(diffMins / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  return `${Math.floor(diffHours / 24)}d ago`;
};

const formatSourceName = (source) =>
  (source || '').replace('reddit_', 'r/').replace('4chan_', '/').replace(/_/g, '');

const scoreTagClass = (score) => {
  if (score === null || score === undefined) return 'border-slate-700 text-slate-400';
  if (score >= 0.1) return 'border-green-400/20 text-green-300';
  if (score <= -0.1) return 'border-red-400/20 text-red-300';
  return 'border-slate-700 text-slate-300';
};

const formatScore = (score) => {
  if (score === null || score === undefined) return 'Pending';
  return `${score > 0 ? '+' : ''}${score.toFixed(2)}`;
};

const sourceOptions = [
  { value: null, label: 'All sources' },
  { value: 'reddit_bitcoin', label: 'r/bitcoin' },
  { value: 'reddit_cryptocurrency', label: 'r/cryptocurrency' },
  { value: 'reddit_ethereum', label: 'r/ethereum' },
  { value: 'reddit_solana', label: 'r/solana' },
];

const PostMetaAndTitle = ({ post, title }) => (
  <div className="min-w-0">
    <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-slate-400">
      <span className="font-medium text-slate-300">{formatSourceName(post.source) || 'Unknown source'}</span>
      <span aria-hidden="true">·</span>
      <span>{formatTimeAgo(post.created_at)}</span>
    </div>
    <p className="mt-1.5 text-sm leading-snug text-slate-200 transition-colors group-hover:text-cyan-200">
      {title}
    </p>
  </div>
);

const PostRow = ({ post }) => {
  const title = post.title || post.content?.slice(0, 160) || 'Untitled post';
  const pending = post.score === null || post.score === undefined;
  const score = (
    <span
      className={`radar-tabular mt-0.5 shrink-0 rounded-md border px-2 py-1 font-mono text-[0.7rem] ${scoreTagClass(post.score)}`}
      title={pending ? 'Sentiment score has not been computed yet' : 'Post sentiment score (-1 to +1)'}
    >
      {formatScore(post.score)}
    </span>
  );

  if (post.url) {
    return (
      <li>
        <a
          href={post.url}
          target="_blank"
          rel="noopener noreferrer"
          className="group flex items-start justify-between gap-4 py-3.5"
        >
          <PostMetaAndTitle post={post} title={title} />
          {score}
        </a>
      </li>
    );
  }

  return (
    <li className="py-3.5">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <PostMetaAndTitle post={post} title={title} />
          {post.content && (
            <details className="group/details mt-2">
              <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 text-xs font-medium text-cyan-300 hover:text-cyan-200 [&::-webkit-details-marker]:hidden">
                Read post text
                <span aria-hidden="true" className="transition-transform group-open/details:rotate-45">+</span>
              </summary>
              <p className="mt-2 whitespace-pre-line text-sm leading-relaxed text-slate-200">
                {post.content}
              </p>
            </details>
          )}
        </div>
        {score}
      </div>
    </li>
  );
};

const RecentPostsFeed = () => {
  const [posts, setPosts] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [selectedSource, setSelectedSource] = useState(null);
  const requestSeq = useRef(0);

  const fetchPosts = useCallback(async (source) => {
    const seq = ++requestSeq.current;
    try {
      const data = await fetchRecentPosts(15, source);
      if (seq !== requestSeq.current) return;
      setPosts(data.posts);
      setTotal(data.total);
      setError(null);
    } catch (err) {
      if (seq !== requestSeq.current) return;
      console.error('Failed to load posts:', err);
      setError('Recent posts are temporarily unavailable');
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchPosts(selectedSource);
    const interval = setInterval(() => fetchPosts(selectedSource), 30000);
    return () => {
      clearInterval(interval);
      // Invalidate any in-flight response from the previous source.
      requestSeq.current += 1;
    };
  }, [fetchPosts, selectedSource]);

  const handleSourceChange = (event) => {
    setPosts([]);
    setTotal(0);
    setError(null);
    setLoading(true);
    setSelectedSource(event.target.value || null);
  };

  return (
    <div className="radar-panel flex h-[500px] flex-col p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-800/80 pb-4">
        <div>
          <h3 className="font-display text-lg font-semibold text-slate-100">Recent collected posts</h3>
          <p className="mt-1 max-w-xl text-xs text-slate-400">
            Auto-refreshes every 30 seconds · scores appear when scoring completes · separate from the 24-hour Panic Score sample
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="relative">
            <label htmlFor="feed-source" className="sr-only">Filter posts by source</label>
            <select
              id="feed-source"
              value={selectedSource || ''}
              onChange={handleSourceChange}
              className="appearance-none rounded-lg border border-slate-700/80 bg-slate-900/60 py-1.5 pl-3 pr-8 text-xs text-slate-300 transition-colors hover:border-slate-600 focus:border-cyan-400/60"
            >
              {sourceOptions.map((source) => (
                <option key={source.value || 'all'} value={source.value || ''}>{source.label}</option>
              ))}
            </select>
            <span aria-hidden="true" className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-[0.65rem] text-slate-400">▾</span>
          </div>
          {!loading && (
            <span className="radar-tabular hidden text-xs text-slate-400 sm:inline">
              {total.toLocaleString()} collected
            </span>
          )}
        </div>
      </div>

      {loading ? (
        <div className="mt-5 space-y-5" aria-busy="true">
          {Array.from({ length: 6 }).map((_, index) => (
            <div key={index} className="animate-pulse">
              <div className="h-2.5 w-28 rounded bg-slate-800" />
              <div className="mt-2.5 h-3.5 w-4/5 rounded bg-slate-800/80" />
            </div>
          ))}
        </div>
      ) : error && posts.length === 0 ? (
        <div className="flex flex-1 items-center justify-center text-sm text-slate-400">{error}</div>
      ) : posts.length === 0 ? (
        <div className="flex flex-1 items-center justify-center text-sm text-slate-400">
          No recent posts found for this source
        </div>
      ) : (
        <ul className="mt-1 flex-1 divide-y divide-slate-800/70 overflow-y-auto pr-1">
          {posts.map((post) => (
            <PostRow key={post.id} post={post} />
          ))}
        </ul>
      )}
    </div>
  );
};

export default RecentPostsFeed;
