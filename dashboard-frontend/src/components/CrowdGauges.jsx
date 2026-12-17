import { tone } from './ui/tones';
import { formatRatePercent } from '../utils/format';

const GAUGE_DEFS = [
  {
    key: 'fear',
    label: 'Explicit fear phrases',
    tooltip: 'Posts containing literal panic or capitulation language (for example, “panic sell”)',
    toneKey: 'bear',
    glyph: '\u25BC',
  },
  {
    key: 'euphoria',
    label: 'Explicit euphoria phrases',
    tooltip: 'Posts containing literal moon or FOMO language (for example, “to the moon”)',
    toneKey: 'bull',
    glyph: '\u25B2',
  },
  {
    key: 'warning',
    label: 'Warning/scam phrases',
    tooltip: 'Posts containing scam alerts or exchange complaints',
    toneKey: 'accent',
    glyph: '\u25C6',
  },
];

const GaugeBar = ({ label, value, toneKey, glyph, tooltip }) => {
  const t = tone(toneKey);
  const hasValue = typeof value === 'number' && Number.isFinite(value);
  const fraction = hasValue ? Math.min(1, Math.max(0, value)) : 0;
  const pct = fraction * 100;
  return (
    <div title={tooltip}>
      <div className="mb-1.5 flex items-baseline justify-between gap-3">
        <span className="inline-flex items-center gap-1.5 text-sm text-slate-300">
          <span aria-hidden="true" className={`text-[0.6rem] ${t.text}`}>{glyph}</span>
          {label}
        </span>
        <span className={`radar-tabular text-sm font-medium ${hasValue ? 'text-slate-200' : 'text-slate-500'}`}>
          {hasValue
            ? formatRatePercent(fraction, fraction > 0 && fraction < 0.001 ? 2 : 1)
            : 'Unavailable'}
        </span>
      </div>
      <div className="relative h-1.5 overflow-hidden rounded-full bg-slate-800/80">
        {hasValue && (
          <div
            className={`h-full rounded-full ${t.dot} transition-[width] duration-500`}
            style={{ width: `${pct}%` }}
            role="progressbar"
            aria-valuenow={Number(pct.toFixed(2))}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-label={label}
          />
        )}
      </div>
    </div>
  );
};

const CrowdGauges = ({
  explicitFearPhraseRate,
  explicitEuphoriaPhraseRate,
  warningScamPhraseRate,
}) => {
  const values = [
    { ...GAUGE_DEFS[0], value: explicitFearPhraseRate },
    { ...GAUGE_DEFS[1], value: explicitEuphoriaPhraseRate },
    { ...GAUGE_DEFS[2], value: warningScamPhraseRate },
  ];
  const numeric = values.map((item) => item.value).filter((value) => typeof value === 'number');

  if (numeric.length === 0) {
    return (
      <div>
        <h3 className="font-display text-lg font-semibold text-slate-100">Explicit phrase triggers</h3>
        <p className="mt-2 text-sm leading-relaxed text-slate-500">
          Unavailable — phrase-rate data could not be loaded. No missing rate has been replaced with zero.
        </p>
      </div>
    );
  }

  const hasAllValues = numeric.length === values.length;
  const [fear, euphoria, warning] = values.map((item) => item.value);
  const noTriggers = hasAllValues && numeric.every((value) => value === 0);
  const dominant = !hasAllValues
    ? 'Partial data'
    : noTriggers
      ? 'No triggers'
      : fear === euphoria && euphoria === warning
        ? 'Balanced'
        : fear >= euphoria && fear >= warning
          ? 'Fear'
          : euphoria >= fear && euphoria >= warning
            ? 'Euphoria'
            : 'Warning';
  const dominantTone = {
    Fear: 'bear',
    Euphoria: 'bull',
    Warning: 'accent',
    Balanced: 'neutral',
    'No triggers': 'neutral',
    'Partial data': 'warn',
  }[dominant];

  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="font-display text-lg font-semibold text-slate-100">Explicit phrase triggers</h3>
        <span className={`text-sm font-medium ${tone(dominantTone).text}`}>{dominant}</span>
      </div>
      <p className="mt-1.5 text-xs leading-relaxed text-slate-500">
        Share of analyzed posts matching literal trigger phrases. Most posts match none, so a low value does not mean calm.
      </p>
      <div className="mt-5 space-y-4">
        {values.map((gauge) => (
          <GaugeBar key={gauge.key} label={gauge.label} value={gauge.value} toneKey={gauge.toneKey} glyph={gauge.glyph} tooltip={gauge.tooltip} />
        ))}
      </div>
      <p className="mt-5 border-t border-slate-800/80 pt-3 text-xs leading-relaxed text-slate-500">
        Literal phrase detectors, not psychological measurements. They miss sarcasm and implicit sentiment.
      </p>
    </div>
  );
};

export default CrowdGauges;
