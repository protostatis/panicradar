#!/usr/bin/env python3
"""Build compact, deterministic diagnostics from committed replay evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "panicradar.recorded-diagnostics.v1"
MODELS = {
    "ppo_macro_wf_early": (
        "scripts/cpm_replay/out/ppo_macro_wf_early_replay_data.json",
        "Macro Allocator",
    ),
    "adaptive_core": (
        "scripts/cpm_replay/out/cpm_replay_data.json",
        "Adaptive Core",
    ),
}
ASSETS = ("BTC", "ETH", "USD")


def _round6(value):
    return float(Decimal(str(value)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))


def unavailable(reason):
    return {"status": "unavailable", "reason": reason}


def finite_vector(value):
    if not isinstance(value, list) or len(value) != 3:
        return False
    if not all(
        isinstance(item, (int, float)) and not isinstance(item, bool) and math.isfinite(item)
        for item in value
    ):
        return False
    if any(item < 0 or item > 1 for item in value):
        return False
    return abs(sum(value) - 1.0) <= 0.01


def _validate_source(data, model):
    if not isinstance(data, dict):
        raise ValueError("source must be a JSON object")
    meta = data.get("meta")
    if not isinstance(meta, dict):
        raise ValueError("source meta missing or malformed")
    if model == "ppo_macro_wf_early" and meta.get("model") != model:
        raise ValueError("source model variant does not match requested model")
    if model == "adaptive_core" and meta.get("model") not in (None, "cpm_ga_lstm"):
        raise ValueError("source model variant does not match requested model")
    frames = data.get("frames")
    if not isinstance(frames, list) or not frames:
        raise ValueError("frames missing or malformed")
    return meta, frames


def _relative_source(source: Path) -> str:
    try:
        return str(source.resolve().relative_to(ROOT))
    except ValueError:
        return str(source)


def build(source: Path, model: str, date: str, *, _data=None, _sha256=None):
    if model not in MODELS:
        raise ValueError(f"unsupported model: {model}")
    if not isinstance(date, str) or not date:
        raise ValueError("decision date is required")
    if _data is None:
        with source.open(encoding="utf-8") as handle:
            data = json.load(handle)
    else:
        data = _data
    meta, frames = _validate_source(data, model)
    indices = [
        index
        for index, frame in enumerate(frames)
        if isinstance(frame, dict) and frame.get("d") == date
    ]
    if len(indices) != 1:
        raise ValueError("decision date missing or duplicated")
    index = indices[0]
    frame = frames[index]
    target_weights = frame.get("w")
    weights = (
        {"status": "recorded", "assets": dict(zip(ASSETS, target_weights))}
        if finite_vector(target_weights)
        else unavailable("frame target weights missing or malformed")
    )
    prior_frame = frames[index - 1] if index else None
    prior_weights = prior_frame.get("w") if isinstance(prior_frame, dict) else None
    delta = (
        {
            "status": "recorded",
            "assets": {
                asset: _round6(Decimal(str(current)) - Decimal(str(previous)))
                for asset, current, previous in zip(ASSETS, target_weights, prior_weights)
            },
            "definition": "target weight at this frame minus prior frame; not a causal explanation",
        }
        if finite_vector(target_weights) and finite_vector(prior_weights)
        else unavailable("prior or current target weights unavailable")
    )
    seeds = data.get("seeds")
    expected_ids = meta.get("seed_ids")
    if not isinstance(expected_ids, list):
        expected_ids = list(seeds) if isinstance(seeds, dict) else []
    expected_ids = [str(seed_id) for seed_id in expected_ids]
    seed_values = []
    missing_ids = []
    for seed_id in expected_ids:
        seed_data = seeds.get(seed_id) if isinstance(seeds, dict) else None
        try:
            values = seed_data["w"][index]
        except (KeyError, IndexError, TypeError):
            values = None
        if finite_vector(values):
            seed_values.append((seed_id, values))
        else:
            missing_ids.append(seed_id)
    if seed_values:
        per_asset = {
            asset: [values[asset_index] for _, values in seed_values]
            for asset_index, asset in enumerate(ASSETS)
        }
        disagreement = {
            "status": "partial" if missing_ids else "recorded",
            "seed_count": len(seed_values),
            "seed_ids": [seed_id for seed_id, _ in seed_values],
            "missing_seed_ids": missing_ids,
            "per_asset": {
                asset: {
                    "min": _round6(min(values)),
                    "max": _round6(max(values)),
                    "range": _round6(
                        Decimal(str(max(values))) - Decimal(str(min(values)))
                    ),
                    "mean": _round6(
                        sum((Decimal(str(value)) for value in values), Decimal(0))
                        / Decimal(len(values))
                    ),
                }
                for asset, values in per_asset.items()
            },
            "definition": (
                "dispersion of recorded seed target weights; not uncertainty or return confidence"
            ),
        }
    else:
        disagreement = unavailable("no valid per-seed target weights recorded for this frame")
    split = meta.get("split") if isinstance(meta.get("split"), dict) else {}
    warmup_end = None
    split_warmup = split.get("static_warmup")
    if isinstance(split_warmup, list) and len(split_warmup) == 2:
        warmup_end = split_warmup[1]
    is_warmup = bool(warmup_end and date <= warmup_end)
    if model == "ppo_macro_wf_early":
        inputs = unavailable("macro proxy snapshots are not included in committed replay artifact")
    else:
        inputs = unavailable(
            "Adaptive Core feature snapshots are not included in committed replay artifact"
        )
    cost_bps = meta.get("cost_bps")
    if (
        isinstance(cost_bps, (int, float))
        and not isinstance(cost_bps, bool)
        and math.isfinite(cost_bps)
        and cost_bps >= 0
    ):
        costs = {
            "status": "recorded",
            "cost_bps": cost_bps,
            "units": "bps per unit L1 turnover",
            "scope": (
                "active weeks only; static warmup has no explicit model cost"
                if model == "ppo_macro_wf_early"
                else "see source model protocol"
            ),
        }
    else:
        costs = unavailable("cost rule absent from source artifact")
    return {
        "schema": SCHEMA,
        "identity": {
            "model": model,
            "label": MODELS[model][1],
            "decision_date": date,
            "cutoff": "not recorded in replay artifact",
            "framing": "weights at this decision apply to the following week",
        },
        "provenance": {
            "source": _relative_source(source),
            "sha256": _sha256 or hashlib.sha256(source.read_bytes()).hexdigest(),
        },
        "research_status": "historical simulation; not live inference or investment advice",
        "decision_status": (
            "static warmup policy, not an active model decision"
            if is_warmup
            else "recorded replay frame"
        ),
        "inputs": inputs,
        "allocation": weights,
        "delta_from_prior_frame": delta,
        "seed_disagreement": disagreement,
        "policy_sensitivity": unavailable(
            "policy mean-action sensitivities/features were not recorded"
        ),
        "feature_attribution": unavailable("unsupported: no attribution recorded for this model"),
        "costs": costs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--date", required=True)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    source = args.source or ROOT / MODELS[args.model][0]
    result = build(source, args.model, args.date)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
