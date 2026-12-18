#!/usr/bin/env python3
"""Build compact, deterministic diagnostics from committed replay evidence."""
import argparse
import hashlib
import json
import math
from pathlib import Path

SCHEMA = "panicradar.recorded-diagnostics.v1"
MODELS = {
    "ppo_macro_wf_early": ("scripts/cpm_replay/out/ppo_macro_wf_early_replay_data.json", "Macro Allocator"),
    "adaptive_core": ("scripts/cpm_replay/out/cpm_replay_data.json", "Adaptive Core"),
}
ASSETS = ("BTC", "ETH", "USD")


def unavailable(reason):
    return {"status": "unavailable", "reason": reason}


def finite_vector(value):
    return (isinstance(value, list) and len(value) == 3 and
            all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in value))


def build(source: Path, model: str, date: str):
    with source.open(encoding="utf-8") as f:
        data = json.load(f)
    meta = data.get("meta")
    if not isinstance(meta, dict) or meta.get("model") != model:
        raise ValueError("source model variant does not match requested model")
    frames = data.get("frames")
    if not isinstance(frames, list):
        raise ValueError("frames missing or malformed")
    indices = [i for i, frame in enumerate(frames) if isinstance(frame, dict) and frame.get("d") == date]
    if len(indices) != 1:
        raise ValueError("decision date missing or duplicated")
    i, frame = indices[0], frames[indices[0]]
    w = frame.get("w")
    weights = {"status": "recorded", "assets": dict(zip(ASSETS, w))} if finite_vector(w) else unavailable("frame target weights missing or malformed")
    prev = frames[i-1].get("w") if i else None
    delta = ({"status": "recorded", "assets": dict(zip(ASSETS, [a-b for a,b in zip(w, prev)])), "definition": "target weight at this frame minus prior frame; not a causal explanation"}
             if finite_vector(w) and finite_vector(prev) else unavailable("prior or current target weights unavailable"))
    seeds = data.get("seeds")
    seed_values = []
    if isinstance(seeds, dict):
        for sid in sorted(seeds):
            obj = seeds[sid]
            try:
                sw = obj["w"][i]
                if finite_vector(sw): seed_values.append((sid, sw))
            except (KeyError, IndexError, TypeError):
                continue
    if seed_values:
        per_asset = {asset: [v[j] for _, v in seed_values] for j, asset in enumerate(ASSETS)}
        disagreement = {"status": "recorded", "seed_count": len(seed_values), "seed_ids": [sid for sid,_ in seed_values],
                        "per_asset": {a: {"min": min(v), "max": max(v), "range": max(v)-min(v), "mean": sum(v)/len(v)} for a,v in per_asset.items()},
                        "definition": "dispersion of recorded seed target weights; not uncertainty or return confidence"}
    else:
        disagreement = unavailable("no valid per-seed target weights recorded for this frame")
    warmup_end = (meta.get("split") or {}).get("static_warmup", [None, None])[1]
    is_warmup = bool(warmup_end and date <= warmup_end)
    inputs = unavailable("macro proxy snapshots are not included in committed replay artifact") if model == "ppo_macro_wf_early" else unavailable("Adaptive Core feature snapshots are not included in committed replay artifact")
    return {"schema": SCHEMA, "identity": {"model": model, "label": MODELS[model][1], "decision_date": date,
             "cutoff": "not recorded in replay artifact", "framing": "weights at this decision apply to the following week"},
            "provenance": {"source": str(source), "sha256": hashlib.sha256(source.read_bytes()).hexdigest()},
            "research_status": "historical simulation; not live inference or investment advice",
            "decision_status": "static warmup policy, not an active model decision" if is_warmup else "recorded replay frame",
            "inputs": inputs, "allocation": weights, "delta_from_prior_frame": delta,
            "seed_disagreement": disagreement,
            "policy_sensitivity": unavailable("policy mean-action sensitivities/features were not recorded"),
            "feature_attribution": unavailable("unsupported: no attribution recorded for this model"),
            "costs": {"status": "recorded", "cost_bps": meta.get("cost_bps")} if isinstance(meta.get("cost_bps"), (int,float)) else unavailable("cost rule absent from source artifact")}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", choices=MODELS, required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--source", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    source = a.source or Path(__file__).resolve().parents[2] / MODELS[a.model][0]
    result = build(source, a.model, a.date)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, sort_keys=True, separators=(",", ":"))+"\n", encoding="utf-8")


if __name__ == "__main__": main()
