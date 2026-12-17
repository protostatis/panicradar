import { tone } from './ui/tones';

const VolatilityOutlook = ({ volatilityState, sentimentState }) => {
  if (!volatilityState || volatilityState === 'Unknown' || !sentimentState) {
    return (
      <div>
        <h3 className="font-display text-lg font-semibold text-slate-100">Volatility context</h3>
        <p className="mt-2 text-sm leading-relaxed text-slate-500">
          The market summary could not be loaded. Missing volatility or sentiment is not treated as neutral.
        </p>
      </div>
    );
  }

  const isElevatedSentiment = sentimentState === 'Bullish' || sentimentState === 'Bearish';
  const highVol = volatilityState === 'High' || volatilityState === 'Extreme';
  const summary = () => {
    if (highVol && isElevatedSentiment) {
      return {
        toneKey: 'danger',
        title: 'High volatility + one-sided sentiment',
        message: `Realized volatility is ${volatilityState.toLowerCase()} and aggregate sentiment is ${sentimentState.toLowerCase()}. This describes the current backdrop, not what happens next.`,
      };
    }
    if (highVol) {
      return {
        toneKey: 'warn',
        title: 'High realized volatility',
        message: `Recent price moves are large (${volatilityState.toLowerCase()} 24h volatility), while aggregate sentiment remains ${sentimentState.toLowerCase()}. Size and direction are separate questions.`,
      };
    }
    if (isElevatedSentiment) {
      return {
        toneKey: 'warn',
        title: `Aggregate sentiment is ${sentimentState.toLowerCase()}`,
        message: `The weighted sentiment score is ${sentimentState.toLowerCase()}, while realized volatility is ${volatilityState.toLowerCase()}. A sentiment label is not a direction forecast.`,
      };
    }
    return {
      toneKey: 'neutral',
      title: 'Moderate readings',
      message: `Aggregate sentiment is ${sentimentState.toLowerCase()} and realized volatility is ${volatilityState.toLowerCase()}. Both describe current conditions only.`,
    };
  };
  const outlook = summary();
  const outlookTone = tone(outlook.toneKey);

  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="font-display text-lg font-semibold text-slate-100">Volatility context</h3>
        <span className={`text-xs font-medium ${outlookTone.text}`}>{volatilityState} volatility</span>
      </div>
      <p className="mt-3 text-sm font-medium text-slate-200">{outlook.title}</p>
      <p className="mt-1.5 text-sm leading-relaxed text-slate-400">{outlook.message}</p>

      <dl className="mt-5 grid grid-cols-2 gap-4 border-y border-slate-800/80 py-4 text-sm">
        <div>
          <dt className="text-xs text-slate-500">Aggregate sentiment</dt>
          <dd className="mt-1 font-medium text-slate-200">{sentimentState}</dd>
        </div>
        <div>
          <dt className="text-xs text-slate-500">24h volatility state</dt>
          <dd className="mt-1 font-medium text-slate-200">{volatilityState}</dd>
        </div>
      </dl>

      <p className="mt-3 text-xs leading-relaxed text-slate-500">
        Compares aggregate sentiment with realized 24h volatility. Not a price-direction forecast.
      </p>
    </div>
  );
};

export default VolatilityOutlook;
