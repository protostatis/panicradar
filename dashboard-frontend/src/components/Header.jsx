import { useState } from 'react';
import { Link, useLocation } from 'react-router-dom';

const RadarIcon = ({ className = 'h-10 w-10' }) => (
  <svg className={className} viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="1.5" className="text-cyan-400/60" />
    <circle cx="12" cy="12" r="6.5" stroke="currentColor" strokeWidth="1" className="text-cyan-400/45" />
    <circle cx="12" cy="12" r="3" stroke="currentColor" strokeWidth="1" className="text-cyan-400/30" />
    <circle cx="12" cy="12" r="1.5" fill="currentColor" className="text-cyan-300" />
    <line x1="12" y1="12" x2="12" y2="2" stroke="url(#sweepGradient)" strokeWidth="2" strokeLinecap="round" />
    <circle cx="15" cy="7" r="1.5" fill="currentColor" className="text-rose-400 animate-pulse" />
    <defs>
      <linearGradient id="sweepGradient" x1="12" y1="12" x2="12" y2="2" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#22d3ee" stopOpacity="0.2" />
        <stop offset="100%" stopColor="#22d3ee" stopOpacity="1" />
      </linearGradient>
    </defs>
  </svg>
);

const NAV_ITEMS = [
  { path: '/news', label: 'Briefing' },
  { path: '/dashboard', label: 'Dashboard' },
  { path: '/portfolio', label: 'Portfolio' },
  { path: '/learn', label: 'Learn' },
  { path: '/sources', label: 'Sources' },
  { path: '/beliefs', label: 'Beliefs' },
  { path: '/blog', label: 'Research' },
  { path: '/about', label: 'About' },
];

const Header = () => {
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const currentPath = location.pathname.replace(/\/+$/, '') || '/';

  const isActive = (path) => currentPath === path || currentPath.startsWith(`${path}/`);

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

          <nav className="hidden items-center gap-0.5 lg:flex xl:gap-1" aria-label="Primary">
            {NAV_ITEMS.map((item) => {
              const active = isActive(item.path);
              const navClass = `inline-flex min-h-9 items-center whitespace-nowrap rounded-lg px-2.5 py-2 text-sm font-medium transition-colors xl:px-3.5 ${
                active
                  ? 'bg-cyan-400/10 text-cyan-100 ring-1 ring-cyan-300/25'
                  : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-100'
              }`;
              return item.standalone ? (
                <a key={item.path} href={item.path} className={navClass}>
                  {item.label}
                </a>
              ) : (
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
          </nav>

          <button
            type="button"
            className="rounded-lg p-2 text-slate-400 transition-colors hover:bg-slate-800 hover:text-slate-200 lg:hidden"
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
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
        <nav id="mobile-navigation" className="border-t border-slate-800 bg-slate-950/95 backdrop-blur-sm lg:hidden" aria-label="Mobile">
          <div className="space-y-1 px-4 py-3">
            {NAV_ITEMS.map((item) => {
              const active = isActive(item.path);
              const mobileClass = `block rounded-lg px-4 py-3 text-sm font-medium transition-colors ${
                active
                  ? 'bg-cyan-400/10 text-cyan-100 ring-1 ring-cyan-300/25'
                  : 'text-slate-400 hover:bg-slate-800 hover:text-slate-200'
              }`;
              return item.standalone ? (
                <a
                  key={item.path}
                  href={item.path}
                  onClick={() => setMobileMenuOpen(false)}
                  className={mobileClass}
                >
                  {item.label}
                </a>
              ) : (
                <Link
                  key={item.path}
                  to={item.path}
                  onClick={() => setMobileMenuOpen(false)}
                  aria-current={active ? 'page' : undefined}
                  className={mobileClass}
                >
                  {item.label}
                </Link>
              );
            })}
          </div>
        </nav>
      )}
    </header>
  );
};

export default Header;
