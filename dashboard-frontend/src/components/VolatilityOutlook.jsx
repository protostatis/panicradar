import Panel from './ui/Panel';
import { tone } from './ui/tones';

const VolatilityOutlook = ({ volatilityState, sentimentState }) => {
  if (!volatilityState || volatilityState === 'Unknown' || !sentimentState) {
    return (
      <Panel pad="md">
        <h3 className="text-base font-semibold text-slate-100">Volatility context unavailable</h3>
        <p className="mt-2 text-sm leading-relaxed text-slate-400">
          The market summary could not be loaded. Missing volatility or sentiment is not treated as neutral.
        </p>
      </Panel>
    );
  }
  const isElevatedSentiment = sentimentState === 'Bullish' || sentimentState === 'Bearish';
  const highVol = volatilityState === 'High' || volatilityState === 'Extreme';
  const summary = () => {
    if (highVol && isElevatedSentiment) {
      return { toneKey: 'danger', title: 'High volatility + one-sided sentiment', message: `Realized volatility is ${volatilityState.toLowerCase()} and aggregate sentiment is ${sentimentState.toLowerCase()}. This describes the current backdrop, not what happens next.` };
    }
    if (highVol) {
      return { toneKey: 'warn', title: 'High realized volatility', message: `Recent price moves are large (${volatilityState.toLowerCase()} 24h volatility), while aggregate sentiment remains ${sentimentState.toLowerCase()}. Size and direction are separate questions.` };
    }
    if (isElevatedSentiment) {
      return { toneKey: 'warn', title: `Aggregate sentiment is ${sentimentState.toLowerCase()}`, message: `The weighted sentiment score is ${sentimentState.toLowerCase()}, while realized volatility is ${volatilityState.toLowerCase()}. A sentiment label is not a direction forecast.` };
    }
    return { toneKey: 'neutral', title: 'Moderate readings', message: `Aggregate sentiment is ${sentimentState.toLowerCase()} and realized volatility is ${volatilityState.toLowerCase()}. Both describe current conditions only.` };
  };
  const o = summary(), t = tone(o.toneKey);
  return (<Panel pad="md"><div className="flex items-center gap-2 mb-2"><span aria-hidden="true" className={`text-sm ${t.text}`}>{t.glyph}</span><h3 className="text-base font-semibold text-slate-100">{o.title}</h3></div><p className="text-sm leading-relaxed text-slate-400">{o.message}</p><p className="mt-3 text-xs text-slate-500">Compares aggregate sentiment with realized 24h volatility. Not a price-direction forecast.</p></Panel>);
};

export default VolatilityOutlook;
