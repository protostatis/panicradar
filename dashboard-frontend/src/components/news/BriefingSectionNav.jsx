import { useEffect, useRef, useState } from 'react';
import { useScrollFade } from '../ui/useScrollFade';

/**
 * BriefingSectionNav — sticky table-of-contents for the long daily briefing.
 * Tracks the section currently in view via IntersectionObserver and highlights
 * the active link, so readers always know where they are and can jump around.
 *
 * A scroll-aware right-edge fade appears only when the nav overflows (mobile),
 * so it never misleads on desktop where all items fit.
 *
 * Each item: { id, label, count? }
 */
const BriefingSectionNav = ({ items }) => {
  const [activeId, setActiveId] = useState(items[0]?.id || '');
  const scrollRef = useRef(null);
  const { canScrollRight } = useScrollFade(scrollRef, [items]);

  useEffect(() => {
    if (items.length === 0) return undefined;

    let observer;
    const createObserver = () => {
      // Percentage rootMargin resolves against root width; use viewport-height
      // derived pixels so the observation band stays non-empty on wide screens.
      const height = window.innerHeight || 800;
      const top = Math.round(height * 0.28);
      const bottom = Math.round(height * 0.55);
      observer = new IntersectionObserver(
        (entries) => {
          const visible = entries
            .filter((e) => e.isIntersecting)
            .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
          if (visible[0]) setActiveId(visible[0].target.id);
        },
        { rootMargin: `-${top}px 0px -${bottom}px 0px`, threshold: 0 },
      );
      items.forEach(({ id }) => {
        const el = document.getElementById(id);
        if (el) observer.observe(el);
      });
    };

    createObserver();
    const onResize = () => {
      observer?.disconnect();
      createObserver();
    };
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('resize', onResize);
      observer?.disconnect();
    };
  }, [items]);

  if (items.length === 0) return null;

  return (
    <nav aria-label="Briefing sections" className="sticky top-[65px] z-30 -mx-1">
      <div className="relative">
        <div
          ref={scrollRef}
          className="radar-card flex items-center gap-1 overflow-x-auto p-1.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
          {items.map(({ id, label, count }) => {
            const active = activeId === id;
            return (
              <a
                key={id}
                href={`#${id}`}
                className={`group shrink-0 rounded-lg px-3 py-1.5 text-xs font-medium transition-all active:scale-95 ${
                  active
                    ? 'bg-cyan-400/15 text-cyan-300 shadow-[0_0_18px_-6px_rgba(34,211,238,0.5)]'
                    : 'text-slate-400 hover:bg-slate-800 hover:text-slate-200'
                }`}
                aria-current={active ? 'true' : undefined}
              >
                {label}
                {count != null && count > 0 && (
                  <span className="ml-2 rounded-full bg-slate-700/70 px-1.5 py-0.5 text-[0.6rem] font-semibold leading-none text-slate-300 transition-colors group-hover:bg-slate-600/70">
                    {count}
                  </span>
                )}
              </a>
            );
          })}
        </div>
        {canScrollRight && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute right-0 top-0 h-full w-8 rounded-r-xl bg-gradient-to-l from-slate-900 via-slate-900/70 to-transparent"
          />
        )}
      </div>
    </nav>
  );
};

export default BriefingSectionNav;
