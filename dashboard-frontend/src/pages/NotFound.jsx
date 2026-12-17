import { Link } from 'react-router-dom';
import useSEO from '../hooks/useSEO';

const NotFound = () => {
  useSEO({
    title: 'Page not found | PanicRadar',
    description: 'The page you requested could not be found.',
    noindex: true,
  });

  return (
    <section className="radar-panel mx-auto max-w-2xl p-8 text-center sm:p-12">
      <div className="radar-kicker radar-kicker--tick">404</div>
      <h1 className="font-display mt-4 text-3xl font-semibold text-slate-50 sm:text-4xl">
        This page isn’t on the radar
      </h1>
      <p className="mx-auto mt-3 max-w-lg text-sm leading-relaxed text-slate-400">
        The link may be out of date. Start with today’s briefing, the live dashboard, or the guides to the data.
      </p>
      <div className="mt-7 flex flex-wrap justify-center gap-3">
        <Link to="/" className="radar-button-primary px-5 py-2.5 text-sm">Home</Link>
        <Link to="/dashboard" className="radar-button-ghost px-5 py-2.5 text-sm">Live dashboard</Link>
        <Link to="/learn" className="radar-button-ghost px-5 py-2.5 text-sm">Learn</Link>
      </div>
    </section>
  );
};

export default NotFound;
