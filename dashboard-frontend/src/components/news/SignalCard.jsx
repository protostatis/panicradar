import { useState } from 'react';
import { tone } from '../ui/tones';
import ToneBadge from '../ui/ToneBadge';
import { trackEvent, GA_EVENTS } from '../../utils/analytics';

const SURPRISE_TO_TONE = {
  high: { key: 'danger', label: 'High impact' },
  medium: { key: 'warn', label: 'Watch' },
  low: { key: 'neutral', label: 'Context' },
};

const SURPRISE_BORDER = {
  high: 'border-l-red-500',
  medium: 'border-l-amber-500',
  low: 'border-l-slate-500',
};

const SURPRISE_HOVER = {
  high: 'hover:border-red-500/50 hover:shadow-[0_16px_44px_-16px_rgba(239,68,68,0.45)]',
  medium: 'hover:border-amber-500/50 hover:shadow-[0_16px_44px_-16px_rgba(245,158,11,0.30)]',
  low: 'hover:border-slate-400/40 hover:shadow-[0_16px_44px_-16px_rgba(148,163,184,0.22)]',
};

const humanizeKey = (key) =>
  String(key)
    .replace(/_/g, ' ')
    .replace(/^\w/, (c) => c.toUpperCase());

const compactNum = (value) => {
  if (typeof value !== 'number') return String(value);
  if (Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M`;
  if (Math.abs(value) >= 1_000) return `${(value / 1_000).toFixed(1)}K`;
  return value.toLocaleString();
};

const EngagementMetrics = ({ engagement }) => {
  if (!engagement) return null;
  const metrics = Object.entries(engagement)
    .filter(([, value]) => typeof value === 'number' && value > 0)
    .slice(0, 4);
  if (metrics.length === 0) return null;

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs">
      {metrics.map(([key, value]) => (
        <span key={key} className="inline-flex items-center gap-1.5">
          <span aria-hidden="true" className="h-1 w-1 rounded-full bg-slate-600" />
          <span className="text-slate-500">{humanizeKey(key)}</span>
          <span className="radar-tabular font-medium text-slate-300">{compactNum(value)}</span>
        </span>
      ))}
    </div>
  );
};

const SourceChain = ({ source }) => {
  const nodes = source.split(/\s*[→>]\s*/).map((item) => item.trim()).filter(Boolean);
  if (nodes.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center justify-end gap-1">
      {nodes.map((node, index) => (
        <span key={`${node}-${index}`} className="inline-flex items-center">
          <span className="rounded border border-slate-700/80 bg-slate-800/60 px-2 py-0.5 font-mono text-[0.7rem] text-slate-300">
            {node}
          </span>
          {index < nodes.length - 1 && (
            <span aria-hidden="true" className="mx-1 text-xs text-slate-600">→</span>
          )}
        </span>
      ))}
    </div>
  );
};

const SignalCard = ({ signal, briefingDate, index = 0 }) => {
  const [shareState, setShareState] = useState('idle');
  const level = signal.surprise_score;
  const mapping = SURPRISE_TO_TONE[level] || SURPRISE_TO_TONE.low;
  const t = tone(mapping.key);
  const borderColor = SURPRISE_BORDER[level] || 'border-l-slate-600';
  const hoverGlow = SURPRISE_HOVER[level] || SURPRISE_HOVER.low;
  const rawUrl = signal.url || signal.link;
  const externalUrl = typeof rawUrl === 'string' && /^https?:\/\//i.test(rawUrl) ? rawUrl : null;
  const signalAnchor = `signal-${index + 1}`;

  const handleShare = async () => {
    // The briefing endpoint only serves the current edition. Share the stable
    // section URL plus a dated headline rather than an anchor that would point
    // at a different story after tomorrow's briefing replaces today's.
    const url = `${window.location.origin}/news#signals`;
    const datePart = briefingDate ? ` (${briefingDate})` : '';
    const text = `PanicRadar daily briefing${datePart}: ${signal.headline} — ${signal.source}`;
    trackEvent(GA_EVENTS.SIGNAL_SHARE_CLICK, { label: 'signal_link' });

    if (navigator.share) {
      try {
        await navigator.share({ title: 'PanicRadar signal', text, url });
        return;
      } catch (err) {
        if (err?.name === 'AbortError') return;
      }
    }
    try {
      await navigator.clipboard.writeText(`${text}\n${url}`);
      setShareState('copied');
      setTimeout(() => setShareState('idle'), 1800);
    } catch {
      setShareState('idle');
    }
  };

  const cardClasses = `radar-card group border-l-2 ${borderColor} p-5 transition-all duration-200 hover:-translate-y-0.5 sm:p-6 ${hoverGlow}`;

  return (
    <article id={signalAnchor} className={`${cardClasses} scroll-mt-28`}>
      <div className="mb-3 flex items-start justify-between gap-3">
        <ToneBadge
          toneKey={mapping.key}
          label={mapping.label}
          title={`Editorial impact level: ${level}`}
        />
        <SourceChain source={signal.source} />
      </div>

      <h3 className="mb-2 text-base font-semibold leading-snug text-slate-100 sm:text-lg">
        {externalUrl ? (
          <a href={externalUrl} target="_blank" rel="noopener noreferrer" className="hover:text-cyan-200">
            {signal.headline}
          </a>
        ) : (
          signal.headline
        )}
      </h3>

      <p className="mb-3 text-sm leading-relaxed text-slate-400">
        {signal.why_interesting}
      </p>

      {signal.content_hook && (
        <blockquote className="mb-3 rounded-r border-l-2 border-green-500/50 bg-slate-950/50 py-2 pl-4">
          <p className="text-sm italic leading-relaxed text-slate-300">
            {signal.content_hook}
          </p>
        </blockquote>
      )}

      {signal.video_hook && (
        <div className="mb-3 flex items-center gap-2 rounded-lg border border-cyan-400/20 bg-cyan-400/5 px-3 py-2">
          <span aria-hidden="true" className="text-sm">▶</span>
          <span className="text-sm text-cyan-200">{signal.video_hook}</span>
        </div>
      )}

      <div className="flex flex-col gap-2.5 border-t border-slate-700/40 pt-3">
        {signal.discovered_via && (
          <div className="text-xs text-slate-500">
            <span className="text-slate-600">Found via </span>
            <span className="font-mono text-slate-400">{signal.discovered_via}</span>
          </div>
        )}
        <EngagementMetrics engagement={signal.engagement} />
        <div className="flex flex-wrap items-center justify-between gap-3">
          {externalUrl ? (
            <a
              href={externalUrl}
              target="_blank"
              rel="noopener noreferrer"
              className={`inline-flex items-center gap-1 text-xs font-medium transition-transform duration-200 group-hover:translate-x-0.5 ${t.text}`}
            >
              Read original source
              <span aria-hidden="true">↗</span>
            </a>
          ) : (
            <span className="text-xs text-slate-500">No external source link provided</span>
          )}
          <button
            type="button"
            onClick={handleShare}
            className="radar-button-ghost px-3 py-1.5 text-xs"
            aria-label={`Share signal: ${signal.headline}`}
          >
            {shareState === 'copied' ? 'Link copied' : 'Share signal'}
          </button>
        </div>
      </div>
    </article>
  );
};

export default SignalCard;
