import { useEffect, useRef, useState } from 'react';
import { useScrollFade } from './useScrollFade';

/**
 * Sticky section jump-bar for the long live dashboard.
 * Mirrors BriefingSectionNav so readers can jump between overview, score,
 * history, feed, and source evidence without scrolling through 6k+ pixels.
 */
const DashboardSectionNav = ({ items }) => {
  const [activeId, setActiveId] = useState(items[0]?.id || '');
  const scrollRef = useRef(null);
  const { canScrollRight } = useScrollFade(scrollRef, [items]);

  useEffect(() => {
    if (items.length === 0) return undefined;

    let observer;
    const createObserver = () => {
      // IntersectionObserver percentage margins resolve against root width,
      // so derive the observation band from viewport height in pixels instead.
      const height = window.innerHeight || 800;
      const top = Math.round(height * 0.28);
      const bottom = Math.round(height * 0.55);
      observer = new IntersectionObserver(
        (entries) => {
          const visible = entries
            .filter((entry) => entry.isIntersecting)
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
    <nav aria-label="Dashboard sections" className="sticky top-[65px] z-30 -mx-1">
      <div className="relative">
        <div
          ref={scrollRef}
          className="radar-card flex items-center gap-1 overflow-x-auto p-1.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
          {items.map(({ id, label }) => {
            const active = activeId === id;
            return (
              <a
                key={id}
                href={`#${id}`}
                aria-current={active ? 'location' : undefined}
                className={`shrink-0 rounded-lg px-3 py-1.5 text-xs font-medium transition-all active:scale-95 ${
                  active
                    ? 'bg-cyan-400/15 text-cyan-300 shadow-[0_0_18px_-6px_rgba(34,211,238,0.5)]'
                    : 'text-slate-400 hover:bg-slate-800 hover:text-slate-200'
                }`}
              >
                {label}
              </a>
            );
          })}
        </div>
        {canScrollRight && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute right-0 top-0 flex h-full w-12 items-center justify-end rounded-r-xl bg-gradient-to-l from-slate-950/95 via-slate-950/75 to-transparent pr-2 text-xs text-slate-400"
          >
            <span aria-hidden="true">›</span>
          </div>
        )}
      </div>
    </nav>
  );
};

export default DashboardSectionNav;
