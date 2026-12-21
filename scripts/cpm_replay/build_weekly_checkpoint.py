#!/usr/bin/env python3
"""Package selected yearly fold models into the approved weekly checkpoint format."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import torch
from m2_adapters import CHECKPOINT_SCHEMA as MANIFEST_SCHEMA  # noqa: I001
from macro_policy_adapter import CHECKPOINT_SCHEMA
from weekly_inference import MODEL, VARIANT


def _state_tensors(state: dict) -> dict:
    return {
        key: torch.tensor(value) if not torch.is_tensor(value) else value
        for key, value in state.items()
    }


def build_checkpoint(runs_dir: Path, year: int, out_dir: Path, version: str, seeds) -> dict:
    ensemble = []
    for seed in seeds:
        run = torch.load(
            runs_dir / f"wf_early_macro_s{seed}.pt",
            map_location="cpu",
            weights_only=False,
        )
        folds = [item for item in run["models"] if int(item["year"]) == year]
        if len(folds) != 1:
            raise ValueError(f"seed {seed} has no unique {year} fold")
        fold = folds[0]
        mu = [float(x) for x in fold["mu"]]
        sd = [float(x) for x in fold["sd"]]
        if len(mu) != 38 or len(sd) != 38 or any(x <= 0 for x in sd):
            raise ValueError(f"seed {seed} has invalid normalization vectors")
        ensemble.append({"state": _state_tensors(fold["state"]), "mu": mu, "sd": sd})
    out_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = out_dir / f"macro_early_{year}_ensemble.pt"
    torch.save(
        {
            "schema": CHECKPOINT_SCHEMA,
            "feature_set": "price+macro",
            "obs_dim": 41,
            "ensemble": ensemble,
        },
        checkpoint_path,
    )
    digest = hashlib.sha256(checkpoint_path.read_bytes()).hexdigest()
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "model": MODEL,
        "variant": VARIANT,
        "version": version,
        "path": checkpoint_path.name,
        "sha256": digest,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return {"checkpoint": str(checkpoint_path), "manifest": str(manifest_path), "sha256": digest}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--year", type=int, default=2026)
    parser.add_argument("--version", default="owner-approved-2026-fold-v1")
    parser.add_argument("--seeds", default="0,1,2,3,4,5,6,7")
    args = parser.parse_args()
    seeds = [int(item) for item in args.seeds.split(",") if item.strip()]
    try:
        result = build_checkpoint(
            args.runs_dir, args.year, args.out_dir, args.version, seeds
        )
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
