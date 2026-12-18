#!/usr/bin/env python3
"""Build the small /portfolio diagnostics bundle for the latest replay date.

Uses only committed replay JSONs and the stdlib diagnostics builder. Missing
evidence remains explicitly unavailable; no provider data is fetched.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
DEFAULT_MAIN = HERE / "out" / "cpm_replay_data.json"
DEFAULT_MACRO = HERE / "out" / "ppo_macro_wf_early_replay_data.json"
DEFAULT_OUT = REPO_ROOT / "dashboard-frontend" / "public" / "replay" / "portfolio_diagnostics.json"
SCHEMA = "panicradar.portfolio_diagnostics_bundle.v1"


def _load_diagnostics_builder():
    spec = importlib.util.spec_from_file_location(
        "build_recorded_diagnostics", HERE / "build_recorded_diagnostics.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _latest_date(main_source: Path) -> str:
    try:
        data = json.loads(main_source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read main replay source: {exc}") from exc
    frames = data.get("frames") if isinstance(data, dict) else None
    if not isinstance(frames, list) or not frames:
        raise ValueError("main replay source has no frames")
    latest = frames[-1].get("d") if isinstance(frames[-1], dict) else None
    if not isinstance(latest, str) or not latest:
        raise ValueError("main replay latest frame date is missing")
    return latest


def build_bundle(
    main_source: Path = DEFAULT_MAIN,
    macro_source: Path = DEFAULT_MACRO,
    date: str | None = None,
) -> dict:
    date = date or _latest_date(main_source)
    builder = _load_diagnostics_builder()
    def model_bundle(source, model):
        raw = source.read_bytes()
        data = json.loads(raw)
        digest = hashlib.sha256(raw).hexdigest()
        frames = data.get("frames", [])
        latest = builder.build(source, model, date, _data=data, _sha256=digest)
        history = []
        for frame in frames:
            frame_date = frame.get("d") if isinstance(frame, dict) else None
            if not isinstance(frame_date, str):
                continue
            item = builder.build(source, model, frame_date, _data=data, _sha256=digest)
            allocation = item["allocation"]
            delta = item["delta_from_prior_frame"]
            seeds = item["seed_disagreement"]
            compact_seeds = (
                {"status": "unavailable", "reason": seeds.get("reason", "")}
                if seeds.get("status") == "unavailable"
                else {
                    "status": seeds["status"],
                    "seed_count": seeds["seed_count"],
                    "missing_seed_ids": seeds.get("missing_seed_ids", []),
                    "per_asset": {
                        asset: {
                            key: seeds["per_asset"][asset][key]
                            for key in ("min", "max", "range", "mean")
                        }
                        for asset in builder.ASSETS
                    },
                }
            )
            history.append({
                "date": frame_date,
                "decision_status": item["decision_status"],
                "allocation": (
                    {"status": "recorded", "assets": allocation["assets"]}
                    if allocation.get("status") == "recorded"
                    else {"status": "unavailable", "reason": allocation.get("reason", "")}
                ),
                "delta": (
                    {"status": "recorded", "assets": delta["assets"]}
                    if delta.get("status") == "recorded"
                    else {"status": "unavailable", "reason": delta.get("reason", "")}
                ),
                "seed_disagreement": compact_seeds,
            })
        latest["history"] = history
        return latest
    adaptive = model_bundle(main_source, "adaptive_core")
    macro = model_bundle(macro_source, "ppo_macro_wf_early")
    return {
        "schema": SCHEMA,
        "as_of": date,
        "replay_url": "/portfolio/replay",
        "generated_by": "scripts/cpm_replay/build_portfolio_diagnostics.py",
        "models": {
            "adaptive_core": adaptive,
            "macro_allocator": macro,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", help="decision date; defaults to latest main replay frame")
    parser.add_argument("--main-source", type=Path, default=DEFAULT_MAIN)
    parser.add_argument("--macro-source", type=Path, default=DEFAULT_MACRO)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    try:
        bundle = build_bundle(args.main_source, args.macro_source, args.date)
    except ValueError as exc:
        parser.error(str(exc))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(bundle, indent=2, ensure_ascii=False, allow_nan=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote portfolio diagnostics bundle -> {args.out} ({len(bundle['models'])} models)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
