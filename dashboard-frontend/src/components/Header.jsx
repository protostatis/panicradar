import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';

const RadarIcon = ({ className = 'h-10 w-10' }) => (
  <svg className={className} viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="1.5" className="text-cyan-400/60" />
    <circle cx="12" cy="12" r="6.5" stroke="currentColor" strokeWidth="1" className="text-cyan-400/45" />
    <circle cx="12" cy="12" r="3" stroke="currentColor" strokeWidth="1" className="text-cyan-400/30" />
    <circle cx="12" cy="12" r="1.5" fill="currentColor" className="text-cyan-300" />
    <line x1="12" y1="12" x2="12" y2="2" stroke="url(#sweepGradient)" strokeWidth="2" strokeLinecap="round" />
    <circle cx="15" cy="7" r="1.5" fill="currentColor" className="text-rose-400" />
    <defs>
      <linearGradient id="sweepGradient" x1="12" y1="12" x2="12" y2="2" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#22d3ee" stopOpacity="0.2" />
        <stop offset="100%" stopColor="#22d3ee" stopOpacity="1" />
      </linearGradient>
    </defs>
  </svg>
);

const PRIMARY_LINKS = [
  { path: '/news', label: 'Briefing' },
  { path: '/dashboard', label: 'Dashboard' },
  { path: '/learn', label: 'Learn' },
];

const RESEARCH_LINKS = [
  { path: '/blog', label: 'Research Log', description: 'Methodology notes & postmortems' },
  { path: '/sources', label: 'Sources', description: 'Tracked communities & weights' },
  { path: '/beliefs', label: 'Beliefs', description: 'Bayesian source accuracy model' },
  { path: '/portfolio', label: 'Model Portfolio', description: 'Replay backtests (research only)', badge: 'Lab' },
  { path: '/about', label: 'About & Method', description: 'How PanicRadar works' },
];

const LabBadge = () => (
  <span className="rounded-full border border-cyan-400/30 bg-cyan-400/10 px-1.5 py-0.5 text-[10px] font-semibold uppercase leading-none tracking-wider text-cyan-300">
    Lab
  </span>
);

const Header = () => {
  const location = useLocation();
  const [mobileMenuPath, setMobileMenuPath] = useState(null);
  const [researchMenuPath, setResearchMenuPath] = useState(null);
  const researchMenuRef = useRef(null);
  const researchTriggerRef = useRef(null);
  const currentPath = location.pathname.replace(/\/+$/, '') || '/';
  const mobileMenuOpen = mobileMenuPath === location.pathname;
  const researchOpen = researchMenuPath === location.pathname;

  const isActive = (path) => currentPath === path || currentPath.startsWith(`${path}/`);
  const researchActive = RESEARCH_LINKS.some((item) => isActive(item.path));

  useEffect(() => {
    if (!researchOpen) return undefined;

    const handlePointerDown = (event) => {
      if (researchMenuRef.current && !researchMenuRef.current.contains(event.target)) {
        setResearchMenuPath(null);
      }
    };

    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setResearchMenuPath(null);
        researchTriggerRef.current?.focus();
      }
    };

    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [researchOpen]);

  return (
    <header className="radar-header sticky top-0 z-50">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="flex h-16 items-center justify-between gap-4">
          <Link to="/" className="flex shrink-0 items-center gap-2" aria-label="PanicRadar home">
            <RadarIcon className="h-10 w-10" />
            <span className="font-display text-xl font-semibold tracking-tight text-slate-100">
              PanicRadar<span className="text-cyan-400">.ai</span>
            </span>
          </Link>

          <nav className="hidden items-center gap-0.5 md:flex lg:gap-1" aria-label="Primary">
            {PRIMARY_LINKS.map((item) => {
              const active = isActive(item.path);
              const navClass = `inline-flex min-h-9 items-center whitespace-nowrap rounded-lg px-2.5 py-2 text-sm font-medium transition-colors lg:px-3.5 ${
                active
                  ? 'bg-cyan-400/10 text-cyan-100 ring-1 ring-cyan-300/25'
                  : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-100'
              }`;
              return (
                <Link
                  key={item.path}
                  to={item.path}
                  aria-current={active ? 'page' : undefined}
                  className={navClass}
                >
                  {item.label}
                </Link>
              );
            })}

            <div ref={researchMenuRef} className="relative">
              <button
                ref={researchTriggerRef}
                type="button"
                aria-expanded={researchOpen}
                aria-haspopup="menu"
                aria-controls="research-nav-menu"
                onClick={() => setResearchMenuPath(researchOpen ? null : location.pathname)}
                className={`inline-flex min-h-9 items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-2 text-sm font-medium transition-colors lg:px-3.5 ${
                  researchActive
                    ? 'bg-cyan-400/10 text-cyan-100 ring-1 ring-cyan-300/25'
                    : researchOpen
                      ? 'bg-slate-800/70 text-slate-100'
                      : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-100'
                }`}
              >
                <span>Research</span>
                <span
                  aria-hidden="true"
                  className={`inline-block text-[0.7rem] leading-none transition-transform duration-150 ${
                    researchOpen ? 'rotate-180' : ''
                  }`}
                >
                  ▾
                </span>
              </button>

              {researchOpen && (
                <div
                  id="research-nav-menu"
                  role="menu"
                  aria-label="Research & Data"
                  className="absolute right-0 top-full z-50 mt-2 w-72 rounded-xl border border-slate-700/80 bg-slate-950/95 p-2 shadow-2xl shadow-slate-950/80"
                >
                  {RESEARCH_LINKS.map((item) => {
                    const active = isActive(item.path);
                    return (
                      <Link
                        key={item.path}
                        to={item.path}
                        role="menuitem"
                        aria-current={active ? 'page' : undefined}
                        onClick={() => setResearchMenuPath(null)}
                        className={`block rounded-lg px-3 py-2.5 transition-colors ${
                          active
                            ? 'bg-cyan-400/10 text-cyan-100 ring-1 ring-cyan-300/25'
                            : 'text-slate-200 hover:bg-slate-800/80 hover:text-white'
                        }`}
                      >
                        <span className="flex items-center gap-2 text-sm font-medium">
                          <span>{item.label}</span>
                          {item.badge && <LabBadge />}
                        </span>
                        <span className="mt-0.5 block text-xs text-slate-400">
                          {item.description}
                        </span>
                      </Link>
                    );
                  })}
                </div>
              )}
            </div>
          </nav>

          <button
            type="button"
            className="rounded-lg p-2 text-slate-400 transition-colors hover:bg-slate-800 hover:text-slate-200 md:hidden"
            onClick={() => setMobileMenuPath(mobileMenuOpen ? null : location.pathname)}
            aria-label="Toggle menu"
            aria-expanded={mobileMenuOpen}
            aria-controls="mobile-navigation"
          >
            {mobileMenuOpen ? (
              <svg className="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
              </svg>
            ) : (
              <svg className="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2} aria-hidden="true">
                <path strokeLinecap="round" strokeLinejoin="round" d="M4 6h16M4 12h16M4 18h16" />
              </svg>
            )}
          </button>
        </div>
      </div>

      {mobileMenuOpen && (
        <nav id="mobile-navigation" className="border-t border-slate-800 bg-slate-950/95 md:hidden" aria-label="Mobile">
          <div className="space-y-1 px-4 py-3">
            {PRIMARY_LINKS.map((item) => {
              const active = isActive(item.path);
              const mobileClass = `flex min-h-[44px] items-center rounded-lg px-4 py-2 text-sm font-medium transition-colors ${
                active
                  ? 'bg-cyan-400/10 text-cyan-100 ring-1 ring-cyan-300/25'
                  : 'text-slate-400 hover:bg-slate-800 hover:text-slate-200'
              }`;
              return (
                <Link
                  key={item.path}
                  to={item.path}
                  onClick={() => setMobileMenuPath(null)}
                  aria-current={active ? 'page' : undefined}
                  className={mobileClass}
                >
                  {item.label}
                </Link>
              );
            })}

            <div className="mt-2 border-t border-slate-800/80 pt-3">
              <div className="px-4 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Research &amp; Data
              </div>
              <div className="space-y-1">
                {RESEARCH_LINKS.map((item) => {
                  const active = isActive(item.path);
                  const mobileClass = `flex min-h-[44px] items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition-colors ${
                    active
                      ? 'bg-cyan-400/10 text-cyan-100 ring-1 ring-cyan-300/25'
                      : 'text-slate-400 hover:bg-slate-800 hover:text-slate-200'
                  }`;
                  return (
                    <Link
                      key={item.path}
                      to={item.path}
                      onClick={() => setMobileMenuPath(null)}
                      aria-current={active ? 'page' : undefined}
                      className={mobileClass}
                    >
                      <span>{item.label}</span>
                      {item.badge && <LabBadge />}
                    </Link>
                  );
                })}
              </div>
            </div>
          </div>
        </nav>
      )}
    </header>
  );
};

export default Header;
