"""Train/evaluate PPO v0 policies on the CPM replay data.

Examples (run from repo root):
  uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" \
    --with "pyarrow<18" --with torch \
    python scripts/cpm_replay/ppo/train_eval.py --config reg --updates 120 \
      --seeds 0,1,2,3,4,5,6,7 --out-dir scripts/cpm_replay/ppo/checkpoints

  # full reproducible pipeline (training, val selection, test, JSON + report)
  uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" \
    --with "pyarrow<18" --with torch \
    python scripts/cpm_replay/ppo/runner.py --seeds 8
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import numpy as np

from baselines import compute_stats, summarize_seeds
from data import INIT_WEIGHTS, ReplayData, load_replay_data
from env import DEFAULT_CAPS, DEFAULT_COST_BPS, evaluate_rollout
from ppo import PPOConfig, ActorCritic, load_checkpoint, model_logits_fn, save_checkpoint, train_ppo

STAT_KEYS = [
    "final_equity",
    "cagr",
    "vol",
    "sharpe",
    "sortino",
    "max_dd",
    "turnover_1way_wk",
    "cost_drag_bps_ann",
    "mean_w_usd",
]


def make_config(
    name: str,
    updates: Optional[int] = None,
    schedule_updates: Optional[int] = None,
) -> PPOConfig:
    """Named PPO v0 configurations.

    reg  : validation-selected regularized candidate (small MLP, weight decay,
           entropy, lower lr).  Trained up to 240 updates with validation
           checkpoints; the runner selects a global stopping update on val.
    dd5  : larger MLP + explicit drawdown penalty (candidate).
    base : unregularized price-only baseline config (ablation).
    """
    if name == "reg":
        cfg = PPOConfig(
            hidden=32,
            updates=240,
            weight_decay=1e-3,
            ent_coef=0.01,
            lr=2e-4,
            lr_schedule="cosine",
        )
    elif name == "dd5":
        cfg = PPOConfig(
            hidden=64,
            updates=240,
            weight_decay=1e-4,
            ent_coef=0.005,
            lr=3e-4,
            dd_penalty=5.0,
            dd_threshold=0.10,
            lr_schedule="cosine",
        )
    elif name == "base":
        cfg = PPOConfig(
            hidden=64,
            updates=240,
            weight_decay=1e-4,
            ent_coef=0.005,
            lr=3e-4,
            lr_schedule="cosine",
        )
    else:
        raise ValueError(f"unknown config {name}")
    if updates is not None:
        cfg.updates = int(updates)
    if schedule_updates is not None:
        cfg.schedule_updates = int(schedule_updates)
    return cfg


def eval_model_on_split(
    data: ReplayData,
    model: ActorCritic,
    cfg: PPOConfig,
    split: str,
    gate_params: Optional[Dict] = None,
    init_w: np.ndarray = INIT_WEIGHTS,
) -> Dict[str, np.ndarray]:
    if split == "valtest":
        a = data.splits["val"][0]
        b = data.splits["test"][1]
    else:
        a, b = data.splits[split]
    fn = model_logits_fn(model)
    return evaluate_rollout(
        data,
        fn,
        a,
        b,
        cost_bps=cfg.cost_bps,
        caps=np.asarray(cfg.caps, dtype=np.float64),
        init_w=init_w,
        gate_params=gate_params,
    )


def seed_mean_result(results: Sequence[Dict[str, np.ndarray]]) -> Dict[str, np.ndarray]:
    """Mean equity curve across seeds with frame-to-frame wr (CPM convention)."""
    eq = np.mean([r["eq"] for r in results], axis=0)
    wr = np.zeros_like(eq)
    wr[1:] = eq[1:] / eq[:-1] - 1.0
    w = np.mean([r["w"] for r in results], axis=0)
    cost = np.mean([r["cost"] for r in results], axis=0)
    gross = np.mean([r["gross"] for r in results], axis=0)
    gate = np.mean([r["gate"] for r in results], axis=0)
    return {
        "eq": eq,
        "wr": wr,
        "w": w,
        "cost": cost,
        "gross": gross,
        "gate": gate,
        "dates": list(results[0]["dates"]),
    }


def summarize_results(
    results: Sequence[Dict[str, np.ndarray]],
) -> Dict:
    """Per-seed + seed-mean stats for a list of rollout results."""
    per_seed_stats = [
        compute_stats(r["eq"], r["wr"], r["w"], r["cost"]) for r in results
    ]
    mean_res = seed_mean_result(results)
    mean_stats = compute_stats(mean_res["eq"], mean_res["wr"], mean_res["w"], mean_res["cost"])
    seed_summary = summarize_seeds(per_seed_stats, STAT_KEYS)
    return {
        "mean_res": mean_res,
        "mean_stats": mean_stats,
        "per_seed_stats": per_seed_stats,
        "seed_summary": seed_summary,
        "seed_finals": [float(r["eq"][-1]) for r in results],
    }


def evaluate_models(
    data: ReplayData,
    models: Sequence[ActorCritic],
    cfg: PPOConfig,
    split: str,
    gate_params: Optional[Dict] = None,
) -> Dict:
    results = [eval_model_on_split(data, m, cfg, split, gate_params=gate_params) for m in models]
    out = summarize_results(results)
    out["results"] = results
    return out


def gate_grid() -> List[tuple]:
    """Candidate causal vol/trend risk gates (selected on validation only)."""
    cands = [("none", None)]
    for vol_start in (0.45, 0.50, 0.60):
        for vol_full in (0.90, 1.00, 1.15):
            for g_min in (0.05, 0.10, 0.20, 0.30):
                cands.append(
                    (
                        f"vol_{vol_start:.2f}_{vol_full:.2f}_{g_min:.2f}",
                        {
                            "mode": "vol",
                            "vol_start": vol_start,
                            "vol_full": vol_full,
                            "g_min": g_min,
                        },
                    )
                )
    for g_min in (0.10, 0.20, 0.35):
        cands.append(
            (
                f"trend_{g_min:.2f}",
                {"mode": "trend", "g_min": g_min, "mom_thresh": 0.0, "ma_thresh": 0.0},
            )
        )
    for vol_start, vol_full, g_min in ((0.50, 1.00, 0.20), (0.60, 1.15, 0.20), (0.45, 0.90, 0.10)):
        cands.append(
            (
                f"volt_{vol_start:.2f}_{vol_full:.2f}_{g_min:.2f}",
                {
                    "mode": "vol_trend",
                    "vol_start": vol_start,
                    "vol_full": vol_full,
                    "g_min": g_min,
                    "mom_thresh": 0.0,
                    "ma_thresh": 0.0,
                },
            )
        )
    return cands


def gate_label(params: Optional[Dict]) -> str:
    if not params or params.get("mode", "none") == "none":
        return "none"
    return str(params)


def main() -> None:
    ap = argparse.ArgumentParser(description="Train and evaluate PPO v0 seeds.")
    ap.add_argument("--config", type=str, default="reg", choices=["reg", "dd5", "base"])
    ap.add_argument("--updates", type=int, default=None)
    ap.add_argument("--schedule-updates", type=int, default=None)
    ap.add_argument("--seeds", type=str, default="0,1,2,3,4,5,6,7")
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--split", type=str, default="val", choices=["val", "test", "valtest"])
    args = ap.parse_args()

    data = load_replay_data(verbose=True)
    cfg = make_config(args.config, args.updates, args.schedule_updates)
    seeds = [int(s) for s in args.seeds.split(",") if s.strip() != ""]
    models = []
    for seed in seeds:
        model, info = train_ppo(data, seed=seed, cfg=cfg, verbose=False)
        models.append(model)
        if args.out_dir is not None:
            args.out_dir.mkdir(parents=True, exist_ok=True)
            path = args.out_dir / f"{args.config}_seed{seed}.pt"
            save_checkpoint(str(path), model, cfg, seed)
        print(f"trained seed {seed} params={info['n_params']} updates={cfg.updates}", flush=True)

    ev = evaluate_models(data, models, cfg, args.split)
    ms = ev["mean_stats"]
    print(
        f"\n{args.config} on {args.split} (seed-mean curve): "
        f"final ${ms['final_equity']:.2f} CAGR {ms['cagr']*100:.2f}% vol {ms['vol']*100:.1f}% "
        f"Sharpe {ms['sharpe']:.3f} Sortino {ms['sortino']:.3f} MaxDD {ms['max_dd']*100:.1f}% "
        f"turnover/wk {ms['turnover_1way_wk']:.3f} cost {ms['cost_drag_bps_ann']:.1f}bps/yr"
    )
    print("per-seed finals:", [round(x, 2) for x in ev["seed_finals"]])
    print("per-seed stats:")
    for s, st in zip(seeds, ev["per_seed_stats"]):
        print(
            f"  seed {s}: final {st['final_equity']:.2f} CAGR {st['cagr']*100:.1f}% "
            f"Sharpe {st['sharpe']:.2f} MaxDD {st['max_dd']*100:.1f}% "
            f"turnover {st['turnover_1way_wk']:.3f}"
        )


if __name__ == "__main__":
    main()
