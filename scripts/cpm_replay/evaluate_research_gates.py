#!/usr/bin/env python3
"""Provisional, reproducible evaluation of the pre-registered research gates.

This evaluates the committed early walk-forward replay against the existing
benchmarks and selected comparators. It is deliberately labeled provisional:
the full protocol requires a frozen config, registered trial count, PIT/live
archived inputs, and the locked-test one-shot run. Missing evidence is reported
as insufficient_evidence rather than passed.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_MAIN = HERE / "out" / "cpm_replay_data.json"
DEFAULT_MACRO = HERE / "out" / "ppo_macro_wf_early_replay_data.json"
DEFAULT_PRICE_ONLY = HERE / "out" / "ppo_replay_data.json"
SCHEMA = "panicradar.research_gates.v1"
BENCHMARKS = ("static", "equal", "mom", "btc", "eth")
VALIDATION = ("2022-01-01", "2023-12-31")
LOCKED_TEST = ("2024-01-01", "2026-12-17")


def _mean(values):
    return sum(values) / len(values) if values else 0.0


def _sample_std(values):
    return statistics.stdev(values) if len(values) > 1 else 0.0


def _sharpe(returns):
    std = _sample_std(returns)
    return (_mean(returns) / std * math.sqrt(52.0)) if std > 0 else 0.0


def _stats(returns):
    if len(returns) < 2:
        return {"n": len(returns), "sharpe": None, "cagr": None, "mdd": None}
    equity = [1.0]
    for value in returns:
        equity.append(equity[-1] * (1.0 + value))
    peak = equity[0]
    mdd = 0.0
    for value in equity:
        peak = max(peak, value)
        mdd = min(mdd, value / peak - 1.0)
    return {
        "n": len(returns),
        "sharpe": _sharpe(returns),
        "cagr": equity[-1] ** (52.0 / len(returns)) - 1.0 if equity[-1] > 0 else None,
        "mdd": mdd,
    }


def _ce_gamma2(returns):
    """Certainty-equivalent growth for CRRA gamma=2, annualized."""
    if not returns:
        return None
    inv = [1.0 / (1.0 + value) for value in returns if 1.0 + value > 0]
    if len(inv) != len(returns):
        return None
    weekly_ce = 1.0 / _mean(inv)
    return weekly_ce**52 - 1.0 if weekly_ce > 0 else None


def _returns(series, dates, start, end):
    out = {}
    for index in range(1, len(dates)):
        current = dates[index]
        if not (start <= current <= end):
            continue
        previous = dates[index - 1]
        if previous in series and current in series and series[previous] > 0:
            out[current] = series[current] / series[previous] - 1.0
    return out


def _series_map(frames, key=None):
    out = {}
    for frame in frames:
        date = frame.get("d")
        if not isinstance(date, str):
            continue
        eq = frame.get("eq")
        if isinstance(eq, dict):
            value = eq.get("ai") if key is None else eq.get(key)
        else:
            value = eq
        if isinstance(value, (int, float)):
            out[date] = value
    return out


def _load_inputs(main_path, macro_path, price_only_path):
    main = json.loads(main_path.read_text())
    macro = json.loads(macro_path.read_text())
    dates = [frame["d"] for frame in main["frames"]]
    series = {key: _series_map(main["frames"], key) for key in BENCHMARKS}
    series["adaptive_core"] = _series_map(main["frames"])
    series["macro"] = _series_map(macro["frames"])
    macro_weights = {frame["d"]: frame["w"] for frame in macro["frames"]}
    macro_seeds = {
        seed_id: _series_map([{"d": d, "eq": v} for d, v in zip(dates, seed["eq"])])
        for seed_id, seed in macro.get("seeds", {}).items()
    }
    price_only = None
    if price_only_path and price_only_path.exists():
        raw = json.loads(price_only_path.read_text())
        price_only = _series_map(raw.get("frames", []))
    return dates, series, macro_weights, macro_seeds, price_only


def _paired(macro_returns, comparator_returns):
    dates = sorted(set(macro_returns) & set(comparator_returns))
    return [(macro_returns[d], comparator_returns[d]) for d in dates]


def _block_bootstrap(pairs, block=8, resamples=10000, seed=20261219):
    if len(pairs) < 2:
        return None
    rng = random.Random(seed)
    deltas = []
    for _ in range(resamples):
        sample = []
        while len(sample) < len(pairs):
            start = rng.randrange(len(pairs))
            sample.extend(pairs[start : start + block])
        sample = sample[: len(pairs)]
        macro = [item[0] for item in sample]
        comp = [item[1] for item in sample]
        deltas.append(_sharpe(macro) - _sharpe(comp))
    deltas.sort()
    lo = deltas[int(0.05 * (len(deltas) - 1))]
    hi = deltas[int(0.95 * (len(deltas) - 1))]
    return {"ci90_low": lo, "ci90_high": hi, "resamples": resamples, "block_weeks": block}


def _normal_inv(p):
    return statistics.NormalDist().inv_cdf(min(max(p, 1e-12), 1 - 1e-12))


def _deflated_sharpe_p(returns, trials):
    n = len(returns)
    if n < 3 or not trials or trials < 1:
        return None
    sr = _mean(returns) / _sample_std(returns) if _sample_std(returns) > 0 else 0.0
    centered = [value - _mean(returns) for value in returns]
    variance = sum(x * x for x in centered) / n
    if variance <= 0:
        return None
    skew = sum(x**3 for x in centered) / n / (variance**1.5)
    kurt = sum(x**4 for x in centered) / n / (variance**2)
    v = (1.0 - skew * sr + ((kurt - 1.0) / 4.0) * sr * sr) / (n - 1)
    if v <= 0:
        return None
    if trials == 1:
        expected_max = 0.0
    else:
        gamma = 0.5772156649015329
        expected_max = (1 - gamma) * _normal_inv(1 - 1.0 / trials) + gamma * _normal_inv(
            1 - 1.0 / (trials * math.e)
        )
    sr0 = math.sqrt(v) * expected_max
    z_score = (sr - sr0) / math.sqrt(v)
    return 1.0 - statistics.NormalDist().cdf(z_score)


def _gate(status, **details):
    return {"status": status, **details}


def evaluate(
    main_path=DEFAULT_MAIN,
    macro_path=DEFAULT_MACRO,
    price_only_path=DEFAULT_PRICE_ONLY,
    n_boot=10000,
    trials=None,
    pit_audit_passed=False,
    live_archived_inputs=False,
):
    dates, series, macro_weights, macro_seeds, price_only = _load_inputs(
        main_path, macro_path, price_only_path
    )
    validation = {
        key: _returns(series[key], dates, *VALIDATION) for key in BENCHMARKS
    }
    validation_metrics = {key: _stats(list(values.values())) for key, values in validation.items()}
    strongest = max(BENCHMARKS, key=lambda key: validation_metrics[key]["sharpe"] or -1e9)
    macro_test = _returns(series["macro"], dates, *LOCKED_TEST)
    comp_test = _returns(series[strongest], dates, *LOCKED_TEST)
    paired = _paired(macro_test, comp_test)
    macro_returns = [x[0] for x in paired]
    comp_returns = [x[1] for x in paired]
    macro_stats = _stats(macro_returns)
    comp_stats = _stats(comp_returns)
    delta_sharpe = macro_stats["sharpe"] - comp_stats["sharpe"]
    bootstrap = _block_bootstrap(paired, resamples=n_boot)
    ce_diff = _ce_gamma2(macro_returns) - _ce_gamma2(comp_returns)
    materiality_pass = bool(
        delta_sharpe >= 0.15
        and bootstrap
        and bootstrap["ci90_low"] > 0
        and ce_diff is not None
        and ce_diff > 0
    )
    gates = {
        "G1_materiality": _gate(
            "pass" if materiality_pass else "fail",
            strongest_validation_comparator=strongest,
            comparator_validation_sharpe=validation_metrics[strongest]["sharpe"],
            delta_sharpe=delta_sharpe,
            bootstrap=bootstrap,
            ce_gamma2_difference=ce_diff,
        ),
        "G2_cost_stress": _gate(
            "insufficient_evidence",
            reason=(
                "drift-aware turnover/cost stress is not reconstructable from committed "
                "aggregate replay output"
            ),
        ),
        "G3_risk_matched": _gate(
            "insufficient_evidence", reason="computed after comparator selection"
        ),
        "G4_robustness": _gate(
            "insufficient_evidence", reason="computed after comparator selection"
        ),
        "G5_multiple_testing": _gate(
            "insufficient_evidence",
            reason="registered trial count and frozen spec are required for deflated Sharpe",
        ),
        "G6_incrementality": _gate(
            "insufficient_evidence",
            reason=(
                "H2 gate/simple-rule ablation is not present in the committed replay; "
                "H3 requires PIT audit and live archived inputs"
            ),
            h3_pit_audit_passed=pit_audit_passed,
            h3_live_archived_inputs=live_archived_inputs,
        ),
    }
    # G3: cash-diluted strongly performing comparator matched to Macro test vol.
    macro_vol = _sample_std(macro_returns) * math.sqrt(52.0)
    comp_vol = _sample_std(comp_returns) * math.sqrt(52.0)
    if comp_vol >= macro_vol and comp_vol > 0:
        scale = macro_vol / comp_vol
        matched_comp = [value * scale for value in comp_returns]
        matched_delta = macro_stats["sharpe"] - _sharpe(matched_comp)
        gates["G3_risk_matched"] = _gate(
            "insufficient_evidence",
            comparator=strongest,
            cash_scale=scale,
            matched_vol=macro_vol,
            volatility_delta_sharpe=matched_delta,
            reason=(
                "volatility-matched comparison computed; exposure-matched and max-drawdown-"
                "matched comparisons required by the protocol are not available"
            ),
        )
    else:
        gates["G3_risk_matched"] = _gate(
            "insufficient_evidence",
            reason=(
                "comparator volatility is below Macro volatility; cash dilution cannot match "
                "higher risk"
            ),
            comparator=strongest,
            macro_vol=macro_vol,
            comparator_vol=comp_vol,
        )

    # G4: calendar years, half-years, leave-one-quarter-out, best week/month, seeds.
    by_year = {}
    by_half = {}
    by_quarter = {}
    for (m, c), d in zip(paired, sorted(set(macro_test) & set(comp_test))):
        by_year.setdefault(d[:4], []).append((m, c))
        by_half.setdefault(f"{d[:4]}-{'H1' if int(d[5:7]) <= 6 else 'H2'}", []).append((m, c))
        by_quarter.setdefault(f"{d[:4]}-Q{(int(d[5:7]) - 1) // 3 + 1}", []).append((m, c))
    year_deltas = {
        key: _sharpe([x[0] for x in values]) - _sharpe([x[1] for x in values])
        for key, values in sorted(by_year.items())
        if len(values) >= 2
    }
    half_deltas = {
        key: _sharpe([x[0] for x in values]) - _sharpe([x[1] for x in values])
        for key, values in sorted(by_half.items())
        if len(values) >= 2
    }
    loqo = []
    for quarter in by_quarter:
        subset = [item for key, values in by_quarter.items() if key != quarter for item in values]
        if len(subset) >= 2:
            loqo.append(_sharpe([x[0] for x in subset]) - _sharpe([x[1] for x in subset]))
    loqo_median = statistics.median(loqo) if loqo else None
    best_week = max(range(len(macro_returns)), key=lambda i: macro_returns[i])
    best_week_delta = _sharpe(
        [x for i, x in enumerate(macro_returns) if i != best_week]
    ) - _sharpe([x for i, x in enumerate(comp_returns) if i != best_week])
    month_returns = {}
    for (m, c), d in zip(paired, sorted(set(macro_test) & set(comp_test))):
        month_returns.setdefault(d[:7], []).append((m, c))
    best_month = max(
        month_returns,
        key=lambda key: math.prod(1 + x[0] for x in month_returns[key]) - 1,
    )
    month_delta = _sharpe(
        [
            x[0]
            for key, values in month_returns.items()
            if key != best_month
            for x in values
        ]
    ) - _sharpe(
        [
            x[1]
            for key, values in month_returns.items()
            if key != best_month
            for x in values
        ]
    )
    seed_sharpes = {}
    for seed_id, seed_series in macro_seeds.items():
        seed_returns = _returns(seed_series, dates, *LOCKED_TEST)
        seed_pairs = _paired(seed_returns, comp_test)
        if len(seed_pairs) >= 2:
            seed_sharpes[seed_id] = _sharpe([x[0] for x in seed_pairs])
    median_seed = statistics.median(seed_sharpes.values()) if seed_sharpes else None
    seed_fraction = (
        sum(value > comp_stats["sharpe"] for value in seed_sharpes.values()) / len(seed_sharpes)
        if seed_sharpes
        else None
    )
    robustness_pass = bool(
        sum(value > 0 for value in year_deltas.values()) >= 2
        and len(half_deltas) >= 2
        and sum(value > 0 for value in half_deltas.values()) / len(half_deltas) >= 0.60
        and loqo_median is not None
        and loqo_median > 0
        and best_week_delta > 0
        and month_delta > 0
        and median_seed is not None
        and median_seed > comp_stats["sharpe"]
        and seed_fraction is not None
        and seed_fraction >= 0.60
    )
    gates["G4_robustness"] = _gate(
        "pass" if robustness_pass else "fail",
        year_deltas=year_deltas,
        half_year_deltas=half_deltas,
        leave_one_quarter_out_median=loqo_median,
        remove_best_week_delta=best_week_delta,
        remove_best_month_delta=month_delta,
        seed_median_sharpe=median_seed,
        seed_fraction_beating_comparator=seed_fraction,
    )

    if trials is not None:
        dsr_p = _deflated_sharpe_p(macro_returns, trials)
        gates["G5_multiple_testing"] = _gate(
            "pass" if dsr_p is not None and dsr_p < 0.05 else "fail",
            trials=trials,
            deflated_sharpe_p=dsr_p,
            note="approximate DSR using committed aggregate returns and supplied trial count",
        )

    # G6 H3 vs price-only policy if available.
    if price_only is not None:
        price_test = _returns(price_only, dates, *LOCKED_TEST)
        h3_pairs = _paired(macro_test, price_test)
        h3_macro = [x[0] for x in h3_pairs]
        h3_price = [x[1] for x in h3_pairs]
        h3_delta = _sharpe(h3_macro) - _sharpe(h3_price)
        h3_boot = _block_bootstrap(h3_pairs, resamples=n_boot)
        dsr_pass = gates["G5_multiple_testing"]["status"] == "pass"
        h3_numeric_pass = bool(
            h3_delta >= 0.10 and h3_boot and h3_boot["ci90_low"] > 0
        )
        if (
            pit_audit_passed
            and live_archived_inputs
            and dsr_pass
            and h3_numeric_pass
        ):
            status = "pass"
        elif not (pit_audit_passed and live_archived_inputs and dsr_pass):
            status = "insufficient_evidence"
        else:
            status = "fail"
        gates["G6_incrementality"] = _gate(
            status,
            h3_comparator="price_only_allocator",
            h3_delta_sharpe=h3_delta,
            h3_bootstrap=h3_boot,
            h3_pit_audit_passed=pit_audit_passed,
            h3_live_archived_inputs=live_archived_inputs,
            h3_deflated_sharpe_passed=dsr_pass,
            reason=(
                "H2 ablation unavailable; H3 requires PIT audit, live archived inputs, "
                "and deflated-Sharpe evidence including new trials"
            ),
        )

    required = list(gates)
    failed = [name for name in required if gates[name]["status"] != "pass"]
    decision = "do_not_promote" if failed else "passes_computed_gates_requires_review"
    return {
        "schema": SCHEMA,
        "provisional": True,
        "locked_test": {"start": LOCKED_TEST[0], "end": LOCKED_TEST[1]},
        "validation": {"start": VALIDATION[0], "end": VALIDATION[1]},
        "strongest_validation_comparator": strongest,
        "macro_test_stats": macro_stats,
        "comparator_test_stats": comp_stats,
        "delta_sharpe": delta_sharpe,
        "gates": gates,
        "failed_or_missing_gates": failed,
        "decision": decision,
        "disclaimer": (
            "Provisional research evaluation only; not a frozen protocol run, live signal, "
            "or investment advice."
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main-json", type=Path, default=DEFAULT_MAIN)
    parser.add_argument("--macro-json", type=Path, default=DEFAULT_MACRO)
    parser.add_argument("--price-only-json", type=Path, default=DEFAULT_PRICE_ONLY)
    parser.add_argument("--boot-resamples", type=int, default=10000)
    parser.add_argument("--trials", type=int)
    parser.add_argument("--pit-audit-passed", action="store_true")
    parser.add_argument("--live-archived-inputs", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        report = evaluate(
            args.main_json,
            args.macro_json,
            args.price_only_json,
            n_boot=args.boot_resamples,
            trials=args.trials,
            pit_audit_passed=args.pit_audit_passed,
            live_archived_inputs=args.live_archived_inputs,
        )
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        parser.error(str(exc))
    text = json.dumps(report, indent=2, sort_keys=True, allow_nan=False)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n")
    print(json.dumps({
        "decision": report["decision"],
        "strongest_validation_comparator": report["strongest_validation_comparator"],
        "delta_sharpe": report["delta_sharpe"],
        "failed_or_missing_gates": report["failed_or_missing_gates"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
