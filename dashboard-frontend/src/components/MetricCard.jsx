import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import { tone, levelToTone, categoryToTone } from './ui/tones';

const typeToTone = (type) => {
  switch (type) {
    case 'bullish':
    case 'greed':
      return 'bull';
    case 'bearish':
    case 'fear':
      return 'bear';
    case 'high':
      return 'warn';
    case 'low':
    case 'moderate':
    case 'neutral':
      return 'neutral';
    default:
      return 'neutral';
  }
};

const MetricCard = ({ title, value, subtitle, delta, info, type = 'default', score, category, href }) => {
  const toneKey = useMemo(() => {
    if (type !== 'default') return typeToTone(type);
    if (typeof score === 'number') return levelToTone(score);
    if (category) return categoryToTone(category);
    return 'neutral';
  }, [type, score, category]);
  const t = tone(toneKey);

  const content = (
    <div className="group flex h-full flex-col px-5 py-5 transition-colors hover:bg-slate-900/35 sm:px-6 sm:py-6">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs font-medium text-slate-400">{title}</p>
        <span aria-hidden="true" className={`text-[0.65rem] leading-none ${t.text}`}>{t.glyph}</span>
      </div>
      <div className="font-display radar-tabular mt-3 text-[2.4rem] font-semibold leading-none tracking-tight text-slate-50">
        {value}
      </div>
      <div className="mt-2 flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
        <span className={`text-sm font-medium ${t.text}`}>{subtitle}</span>
        {delta && (
          <span className="radar-tabular text-xs font-medium text-slate-400">
            {delta}
          </span>
        )}
      </div>
      {info && <p className="mt-3 max-w-xs text-xs leading-relaxed text-slate-400">{info}</p>}
    </div>
  );

  if (href) {
    if (href.startsWith('/')) {
      return (
        <Link to={href} className="block h-full focus-visible:bg-slate-900/40">
          {content}
        </Link>
      );
    }
    return (
      <a href={href} target="_blank" rel="noopener noreferrer" className="block h-full focus-visible:bg-slate-900/40">
        {content}
      </a>
    );
  }
  return <div className="h-full">{content}</div>;
};

export default MetricCard;
