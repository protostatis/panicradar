import { BrowserRouter as Router, Routes, Route, useLocation } from 'react-router-dom';
import Header from './components/Header';
import Landing from './pages/Landing';
import Dashboard from './pages/Dashboard';
import Beliefs from './pages/Beliefs';
import Sources from './pages/Sources';
import Blog from './pages/Blog';
import BlogPost from './pages/BlogPost';
import About from './pages/About';
import News from './pages/News';
import Learn from './pages/Learn';
import LearnArticle from './pages/LearnArticle';
import NotFound from './pages/NotFound';
import ModelPortfolio from './pages/ModelPortfolio';
import ModelPortfolioFull from './pages/ModelPortfolioFull';
import PortfolioReplay from './pages/PortfolioReplay';
import usePageTracking from './hooks/usePageTracking';

const footerLinks = [
  { to: '/news', label: 'Briefing' },
  { to: '/dashboard', label: 'Dashboard' },
  { to: '/portfolio', label: 'Portfolio' },
  { to: '/learn', label: 'Learn' },
  { to: '/sources', label: 'Sources' },
  { to: '/beliefs', label: 'Beliefs' },
  { to: '/blog', label: 'Research' },
  { to: '/about', label: 'About & method' },
];

function AppContent() {
  usePageTracking();
  const location = useLocation();
  const path = location.pathname.replace(/\/+$/, '');

  // Full-bleed route for the embedded research replay (no app chrome).
  if (path === '/portfolio/replay') {
    return (
      <div className="min-h-screen bg-[#08101d] text-slate-100">
        <Routes>
          <Route path="/portfolio/replay" element={<PortfolioReplay />} />
        </Routes>
      </div>
    );
  }

  return (
    <div className="radar-site flex min-h-screen flex-col text-slate-100">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[1000] focus:rounded-lg focus:bg-cyan-400 focus:px-4 focus:py-2 focus:font-semibold focus:text-slate-950"
      >
        Skip to main content
      </a>
      <Header />
      <main id="main-content" className="relative z-10 mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-6 lg:px-8">
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/news" element={<News />} />
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/portfolio" element={<ModelPortfolio />} />
          <Route path="/portfolio/full" element={<ModelPortfolioFull />} />
          <Route path="/learn" element={<Learn />} />
          <Route path="/learn/:slug" element={<LearnArticle />} />
          <Route path="/beliefs" element={<Beliefs />} />
          <Route path="/sources" element={<Sources />} />
          <Route path="/blog" element={<Blog />} />
          <Route path="/blog/:slug" element={<BlogPost />} />
          <Route path="/about" element={<About />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
      <footer className="radar-footer relative z-10 mt-16 py-10">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="flex flex-col gap-7">
            <div className="flex flex-col gap-6 md:flex-row md:items-start md:justify-between">
              <div className="max-w-md lg:max-w-xs xl:max-w-sm">
                <div className="font-display text-base font-semibold text-slate-200">
                  PanicRadar<span className="text-cyan-400">.ai</span>
                </div>
                <p className="mt-1.5 text-sm leading-relaxed text-slate-500">
                  Crypto crowd-risk intelligence with inputs, timestamps and limits shown. Informational only — not financial advice.
                </p>
              </div>
              <nav aria-label="Footer" className="flex flex-wrap gap-x-3.5 gap-y-1 text-sm lg:gap-x-3 xl:flex-nowrap xl:gap-x-4">
                {footerLinks.map((link) => (
                  <a key={link.to} href={link.to} className="radar-link min-h-[44px] whitespace-nowrap text-slate-400 transition-colors hover:text-cyan-300 sm:min-h-[36px]">
                    {link.label}
                  </a>
                ))}
              </nav>
            </div>
            <div className="flex flex-col gap-3 border-t border-slate-800/80 pt-5 text-xs text-slate-500 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <a href="https://t.me/PanicRadarAlerts" target="_blank" rel="noopener noreferrer" className="radar-link hover:text-cyan-300">Telegram</a>
                <a href="https://panicradar.substack.com" target="_blank" rel="noopener noreferrer" className="radar-link hover:text-cyan-300">Newsletter</a>
                <a href="https://x.com/PanicRadar_AI" target="_blank" rel="noopener noreferrer" className="radar-link hover:text-cyan-300">Twitter/X</a>
                <a href="/game/" className="radar-link hover:text-cyan-300">BlockCoined game</a>
                <a href="mailto:protostatis.dev@gmail.com?subject=Partnership%20Inquiry" className="radar-link hover:text-cyan-300">Partner with us</a>
              </div>
              <span>Sources include Reddit and Alternative.me’s Fear &amp; Greed Index.</span>
            </div>
          </div>
        </div>
      </footer>
    </div>
  );
}

function App() {
  return (
    <Router>
      <AppContent />
    </Router>
  );
}

export default App;
