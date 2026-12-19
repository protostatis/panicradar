#!/usr/bin/env python3
"""Build the small dashboard model catalog from the committed replay payload.

This deliberately uses only the Python standard library and the reviewed
``out/cpm_replay_data.json`` payload. It does not train models or fetch provider
data, so the /portfolio artifact can be reproduced from a clean checkout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
DEFAULT_SOURCE = HERE / "out" / "cpm_replay_data.json"
DEFAULT_OUT = REPO_ROOT / "dashboard-frontend" / "public" / "replay" / "portfolio_models.json"
SCHEMA = "panicradar.portfolio_models.v1"
ASSETS = ("BTC", "ETH", "USD")
MACRO_VARIANT = "ppo_macro_wf_early"


def _num(value, where):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{where} must be finite")
    return number


def _weights(value, where):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError(f"{where} must be a three-element weights list")
    weights = [_num(item, f"{where}[{index}]") for index, item in enumerate(value)]
    if any(item < 0 or item > 1 for item in weights):
        raise ValueError(f"{where} weights must be between 0 and 1")
    if abs(sum(weights) - 1.0) > 0.01:
        raise ValueError(f"{where} weights must sum to ~1, got {sum(weights):.4f}")
    return weights


def _equity(value, where):
    equity = _num(value, where)
    if equity <= 0:
        raise ValueError(f"{where} must be positive")
    return equity


def _stats(equity):
    if len(equity) < 2:
        raise ValueError("equity series needs at least two frames")
    returns = [equity[index] / equity[index - 1] - 1.0 for index in range(1, len(equity))]
    count = len(returns)
    mean = sum(returns) / count
    variance = sum((item - mean) ** 2 for item in returns) / count
    std = math.sqrt(variance)
    peak = equity[0]
    max_drawdown = 0.0
    for value in equity:
        peak = max(peak, value)
        max_drawdown = min(max_drawdown, value / peak - 1.0)
    return {
        "final_value": round(equity[-1], 2),
        "cagr_pct": round(((equity[-1] / equity[0]) ** (52.0 / count) - 1.0) * 100.0, 1),
        "sharpe": round(mean / std * math.sqrt(52.0) if std > 0 else 0.0, 2),
        "max_drawdown_pct": round(max_drawdown * 100.0, 1),
    }


def _rebase(equity):
    if not equity:
        raise ValueError("cannot rebase an empty equity series")
    first = equity[0]
    if first <= 0:
        raise ValueError("equity start must be positive")
    return [value / first * 1000.0 for value in equity]


def _validate_main_frames(frames):
    if not isinstance(frames, list) or len(frames) < 2:
        raise ValueError("replay frames must contain at least two frames")
    dates = []
    for index, frame in enumerate(frames):
        where = f"frames[{index}]"
        if not isinstance(frame, dict):
            raise ValueError(f"{where} must be an object")
        date = frame.get("d")
        if not isinstance(date, str) or not date:
            raise ValueError(f"{where}.d must be a non-empty ISO date")
        if dates and date <= dates[-1]:
            raise ValueError(f"{where}.d must be strictly increasing")
        dates.append(date)
        if not isinstance(frame.get("eq"), dict):
            raise ValueError(f"{where}.eq must be an object")
        _weights(frame.get("w"), f"{where}.w")
    return dates


def _validate_challenger(challenger, main_dates):
    if not isinstance(challenger, dict):
        raise ValueError("challenger must be an object")
    meta = challenger.get("meta")
    if not isinstance(meta, dict):
        raise ValueError("challenger.meta must be an object")
    if meta.get("model") != MACRO_VARIANT:
        raise ValueError(
            f"unsupported challenger model variant {meta.get('model')!r}; "
            f"expected {MACRO_VARIANT!r}"
        )
    frames = challenger.get("frames")
    if not isinstance(frames, list) or len(frames) < 2:
        raise ValueError("challenger.frames must contain at least two frames")
    date_to_index = {date: index for index, date in enumerate(main_dates)}
    previous = None
    for index, frame in enumerate(frames):
        where = f"challenger.frames[{index}]"
        if not isinstance(frame, dict):
            raise ValueError(f"{where} must be an object")
        date = frame.get("d")
        if date not in date_to_index:
            raise ValueError(f"{where}.d={date!r} is not a date in the main replay")
        position = date_to_index[date]
        if previous is not None and position != previous + 1:
            raise ValueError("challenger dates must be a contiguous subset of replay dates")
        previous = position
        _weights(frame.get("w"), f"{where}.w")
        _equity(frame.get("eq"), f"{where}.eq")
    ch_dates = [frame["d"] for frame in frames]
    if ch_dates != main_dates:
        raise ValueError(
            "challenger frames must match the full main replay timeline for the dashboard catalog"
        )
    start = date_to_index[frames[0]["d"]]
    end = date_to_index[frames[-1]["d"]]
    return meta, frames, start, end


def build_catalog(data, source_path="scripts/cpm_replay/out/cpm_replay_data.json", source_bytes=None):
    """Return the schema-validated catalog derived only from replay payload data."""
    if not isinstance(data, dict):
        raise ValueError("replay source must be a JSON object")
    frames = data.get("frames")
    dates = _validate_main_frames(frames)
    main_meta = data.get("meta")
    if not isinstance(main_meta, dict):
        raise ValueError("replay meta must be an object")

    main_eq = []
    for index, frame in enumerate(frames):
        eq = frame["eq"]
        if "ai" not in eq:
            raise ValueError(f"frames[{index}].eq.ai is missing")
        main_eq.append(_equity(eq["ai"], f"frames[{index}].eq.ai"))

    seed_finals = []
    if isinstance(main_meta.get("seed_finals"), dict):
        seed_finals = [_num(value, "meta.seed_finals") for value in main_meta["seed_finals"].values()]
    models = [
        {
            "id": "adaptive_core",
            "variant": "cpm_ga_lstm",
            "label": "Adaptive Core",
            "method": "CPM weekly walk-forward GA-LSTM allocator",
            "status": "research_backtest",
            "status_label": "Research backtest",
            "window": {"start": dates[0], "end": dates[-1]},
            "metrics": _stats(main_eq),
            "seed_count": int(main_meta.get("seed_count", len(seed_finals))),
            "seed_final_range": [round(min(seed_finals), 2), round(max(seed_finals), 2)]
            if seed_finals
            else None,
            "ensemble": "8-seed mean allocation; band = min-max individual seed paths.",
            "cost_treatment": "No explicit transaction cost in the replay; high-turnover rows are gross.",
            "source": source_path,
            "frames": [
                {"date": frame["d"], "weights": frame["w"], "equity": frame["eq"]["ai"]}
                for frame in frames
            ],
        }
    ]

    challenger = data.get("challenger")
    if challenger is not None:
        ch_meta, ch_frames, ch_start, _ch_end = _validate_challenger(challenger, dates)
        split = ch_meta.get("split") if isinstance(ch_meta.get("split"), dict) else {}
        active_start = split.get("oos", [None])[0] if split.get("oos") else None
        warmup_end = (
            split.get("static_warmup", [None, None])[1]
            if split.get("static_warmup")
            else None
        )
        if active_start not in dates:
            raise ValueError(
                f"challenger active start {active_start!r} is not in the replay dates"
            )
        if warmup_end is not None and warmup_end not in dates:
            raise ValueError(f"challenger warmup end {warmup_end!r} is not in replay dates")
        active_idx = dates.index(active_start)
        if active_idx <= ch_start:
            raise ValueError("challenger active start must follow its first frame")
        ch_eq = [_equity(frame["eq"], f"challenger.frames[{index}].eq") for index, frame in enumerate(ch_frames)]
        ch_seed_finals = []
        if isinstance(ch_meta.get("seed_finals"), dict):
            ch_seed_finals = [
                _num(value, "challenger.meta.seed_finals")
                for value in ch_meta["seed_finals"].values()
            ]
        models.append(
            {
                "id": "macro_allocator",
                "variant": MACRO_VARIANT,
                "label": "Macro Allocator",
                "method": "Macro-conditioned learned policy (PPO), yearly walk-forward",
                "status": "owner_override_experimental_paper",
                "status_label": "Owner-promoted experimental paper · gates not passed",
                "promotion": {
                    "decision": "owner_override_experimental_paper",
                    "approved_at": "2026-12-19",
                    "gate_decision": "do_not_promote",
                    "scope": (
                        "Experimental paper positioning and future paper tracking only; "
                        "not validated and not a live signal."
                    ),
                    "rationale": (
                        "Owner risk acceptance citing drawdown and signal-coverage "
                        "advantage versus simple and Adaptive Core comparators."
                    ),
                    "operational_activation": "disabled",
                },
                "window": {
                    "start": dates[0],
                    "end": dates[-1],
                    "warmup_end": warmup_end,
                    "active_start": active_start,
                },
                "metrics": _stats(ch_eq),
                "active_metrics": _stats(_rebase(ch_eq[active_idx:])),
                "seed_count": int(ch_meta.get("seed_count", len(ch_seed_finals))),
                "seed_final_range": [round(min(ch_seed_finals), 2), round(max(ch_seed_finals), 2)]
                if ch_seed_finals
                else None,
                "ensemble": "Action ensemble: mean target weights across seeds each week, compounded as one portfolio; band = individual seed paths.",
                "cost_treatment": "10 bps per unit L1 turnover; drift-aware.",
                "gates": (
                    "Research gate report remains do_not_promote (G1/G4 fail; "
                    "G2/G3/G5/G6 insufficient evidence). Owner override promotes Macro "
                    "Allocator only as experimental paper; macro history reconstructed, "
                    "not PIT vintage; operational cron/publication disabled."
                ),
                "source": "scripts/cpm_replay/out/ppo_macro_wf_early_replay_data.json",
                "frames": [
                    {"date": frame["d"], "weights": frame["w"], "equity": frame["eq"]}
                    for frame in ch_frames
                ],
            }
        )

    benchmark_defs = [
        ("static", "Fixed Mix 60/30/10"),
        ("equal", "Equal weight"),
        ("mom", "1wk momentum"),
        ("btc", "BTC"),
        ("eth", "ETH"),
    ]
    benchmarks = []
    for key, label in benchmark_defs:
        values = []
        for index, frame in enumerate(frames):
            if key not in frame["eq"]:
                raise ValueError(f"frames[{index}].eq.{key} is missing")
            values.append(_equity(frame["eq"][key], f"frames[{index}].eq.{key}"))
        benchmark = {"id": key, "label": label, "metrics": _stats(values)}
        if key == "static":
            benchmark["cost_treatment"] = "No explicit transaction cost in the replay; rebalanced weekly."
            benchmark["frames"] = [
                {"date": dates[index], "equity": values[index]}
                for index in range(len(values))
            ]
        benchmarks.append(benchmark)

    digest = None
    if source_bytes is not None:
        digest = hashlib.sha256(source_bytes).hexdigest()
    provenance = {
        "source": source_path,
        "source_sha256": digest,
        "generator": "scripts/cpm_replay/build_portfolio_models.py",
    }
    return {
        "schema": SCHEMA,
        "as_of": dates[-1],
        "replay_url": "/portfolio/replay",
        "paper_url": "/replay/algorithms.html",
        "disclaimer": (
            "Research backtests only — not live signals, not the PanicRadar rules portfolio, "
            "and not investment advice. Cost conventions differ by series."
        ),
        "provenance": provenance,
        "models": models,
        "benchmarks": benchmarks,
    }


def build_catalog_from_path(source_path: Path):
    raw = source_path.read_bytes()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"cannot parse replay JSON: {exc}") from exc
    try:
        relative = str(source_path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        relative = str(source_path)
    return build_catalog(data, source_path=relative, source_bytes=raw)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    try:
        catalog = build_catalog_from_path(args.source)
    except ValueError as exc:
        parser.error(str(exc))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(catalog, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    print(f"wrote portfolio model catalog -> {args.out} ({len(catalog['models'])} models)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
