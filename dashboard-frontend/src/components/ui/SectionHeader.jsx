import Kicker from './Kicker';

/**
 * SectionHeader — shared section heading block.
 * `variant="editorial"` is the quieter dashboard style: a short rule and
 * sentence-case label instead of the glowing uppercase kicker.
 */
const SectionHeader = ({
  kicker,
  kickerTick = false,
  title,
  description,
  actions,
  variant = 'default',
  // eslint-disable-next-line no-unused-vars -- used in JSX below
  as: Tag = 'h2',
  className = '',
}) => {
  if (variant === 'editorial') {
    return (
      <div className={`max-w-3xl ${className}`.trim()}>
        {kicker && (
          <div className="flex items-center gap-2.5 text-xs font-medium text-slate-400">
            <span className="h-px w-5 bg-cyan-400/60" aria-hidden="true" />
            {kicker}
          </div>
        )}
        <Tag className="font-display mt-2.5 text-2xl font-semibold tracking-tight text-slate-50 sm:text-[1.75rem]">
          {title}
        </Tag>
        {description && (
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-400">
            {description}
          </p>
        )}
      </div>
    );
  }

  return (
    <div className={`flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between ${className}`.trim()}>
      <div className="min-w-0">
        {kicker && (
          <Kicker tick={kickerTick} className="mb-2">
            {kicker}
          </Kicker>
        )}
        <Tag className="font-display text-2xl font-semibold tracking-tight text-slate-50 sm:text-3xl">
          {title}
        </Tag>
        {description && (
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-400">
            {description}
          </p>
        )}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
};

export default SectionHeader;
