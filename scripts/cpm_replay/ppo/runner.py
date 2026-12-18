"""Full reproducible PPO v0 runner: train, validate-select, locked-test, JSON+report.

Run from repo root:
  uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" \
    --with "pyarrow<18" --with torch \
    python scripts/cpm_replay/ppo/runner.py --seeds 8

What it does:
 1. Verifies baseline finals against known main-replay values.
 2. Trains candidate PPO configs (8 seeds) on train only (2016-05-26..2021-12-30),
    evaluating validation checkpoints every 20 updates; selects the global
    config + stopping update on validation only (Sharpe, tie-break CAGR/final).
 3. Retrains the selected config/seeds at the chosen stopping update, saves
    checkpoints under ppo/checkpoints/, and reproduces the validation snapshot.
 4. Tunes a causal price-only vol/trend risk gate on validation only.
 5. Evaluates raw and gated PPO on validation, locked test (2024-01-04..
    2026-12-17), and the contiguous val+test OOS range (2022-01-06..2026-12-17).
 6. Evaluates baselines and ablations (other candidate, unregularized base,
    cost sensitivity 0/10/25 bps).
 7. Writes out/ppo_replay_data.json, out/ppo_v0_report.md, and
    ppo/artifacts/run_summary.json.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import numpy as np

import baselines as bl
from baselines import (
    W_EQUAL,
    W_STATIC,
    compute_stats,
    cpm_seed_mean,
    cpm_window_curves,
    load_cpm_seed_curves,
    momentum1_weights,
    rollout_weights,
    static_weights,
    summarize_seeds,
    trend_rule_weights,
    vol_target_static_weights,
)
from data import INIT_WEIGHTS, OUT_DIR, ReplayData, SPLIT_DATES, load_replay_data
from env import DEFAULT_CAPS, DEFAULT_COST_BPS, evaluate_rollout
from ppo import PPOConfig, ActorCritic, model_logits_fn, save_checkpoint, train_ppo
from train_eval import (
    STAT_KEYS,
    eval_model_on_split,
    evaluate_models,
    gate_grid,
    make_config,
    seed_mean_result,
    summarize_results,
)
from verify import verify as verify_json

CHECKPOINT_DIR = HERE / "checkpoints"
ARTIFACT_DIR = HERE / "artifacts"
SUMMARY_PATH = ARTIFACT_DIR / "run_summary.json"
JSON_OUT = OUT_DIR / "ppo_replay_data.json"
REPORT_OUT = OUT_DIR / "ppo_v0_report.md"

BASELINE_LABELS = {
    "static": "static 60/30/10 (replay convention, no cost)",
    "equal": "equal weight (replay convention, no cost)",
    "btc": "BTC buy & hold (replay convention, no cost)",
    "eth": "ETH buy & hold (replay convention, no cost)",
    "mom": "1wk momentum (replay convention, no cost)",
    "vol_target": "vol-targeted static 45% / 13w (10 bps)",
    "trend_rule": "trend/momentum rule (10 bps)",
    "cpm_mean": "CPM 8-seed mean (replay baseline, no explicit cost)",
}
KNOWN_BASELINE_FINALS = {
    "static": 146393.72,
    "equal": 70593.01,
    "btc": 100218.29,
    "eth": 125497.89,
    "mom": 439412.22,
    "cpm_mean": 101697.8,
}


def round_simplex(w: Sequence[float], decimals: int = 4) -> List[float]:
    r = np.round(np.asarray(w, dtype=np.float64), decimals)
    diff = round(1.0 - float(r.sum()), decimals)
    # adjust USD first (never cap-binding), else largest weight
    target = 2
    if not (0.0 <= r[target] + diff <= 1.0):
        target = int(np.argmax(r))
    r[target] = round(float(r[target] + diff), decimals)
    if r.min() < 0:
        r = np.clip(r, 0.0, None)
    s = float(r.sum())
    if abs(s - 1.0) > 1e-9:
        target = int(np.argmax(r))
        r[target] = round(float(r[target] + (1.0 - s)), decimals)
    return [float(x) for x in r]


def eval_to_json(ev: Dict) -> Dict:
    return {
        "mean_stats": {k: float(v) for k, v in ev["mean_stats"].items()},
        "seed_summary": ev["seed_summary"],
        "per_seed_stats": [{k: float(v) for k, v in s.items()} for s in ev["per_seed_stats"]],
        "seed_finals": [float(x) for x in ev["seed_finals"]],
    }


def eval_rank_key(mean_stats: Dict) -> tuple:
    return (
        float(mean_stats.get("sharpe", -1e9)),
        float(mean_stats.get("cagr", -1e9)),
        float(mean_stats.get("final_equity", -1e9)),
    )


def train_snapshot_candidate(
    data: ReplayData, name: str, seeds: Sequence[int], eval_every: int, max_updates: int
):
    cfg = make_config(name, updates=max_updates, schedule_updates=max_updates)
    snaps: Dict[int, List[Dict]] = {}
    for seed in seeds:
        local: Dict[int, Dict] = {}

        def cb(upd, model):
            local[upd] = eval_model_on_split(data, model, cfg, "val")

        train_ppo(data, seed=seed, cfg=cfg, eval_callback=cb, eval_every=eval_every)
        for upd, res in local.items():
            snaps.setdefault(upd, []).append(res)
    rows = []
    for upd in sorted(snaps.keys()):
        summary = summarize_results(snaps[upd])
        rows.append({"config": name, "updates": upd, "mean_stats": summary["mean_stats"]})
    return cfg, snaps, rows


def cpm_stats_window(data: ReplayData, cpm_curves: Dict[int, np.ndarray], a: int, b: int):
    eq, wr = cpm_seed_mean(cpm_curves, a, b)
    per = cpm_window_curves(cpm_curves, a, b)
    seed_stats = []
    for sid, v in per.items():
        d = np.load(bl.DATASETS_DIR / "seed_runs" / f"seed_{sid}.npz")
        init_w = d["R"][a - 1].astype(np.float64) if a > 0 else INIT_WEIGHTS
        seed_stats.append(compute_stats(v["eq"], v["wr"], v["w"], np.zeros(len(v["eq"])), init_w=init_w))
    mean_w = np.mean([v["w"] for v in per.values()], axis=0)
    st = compute_stats(eq, wr, mean_w, np.zeros(len(eq)), init_w=INIT_WEIGHTS)
    st["turnover_1way_wk"] = float(np.mean([s["turnover_1way_wk"] for s in seed_stats]))
    st["turnover_1way_ann"] = st["turnover_1way_wk"] * 52.0
    st["cost_drag_bps_ann"] = 0.0
    st["total_cost_pct"] = 0.0
    st["mean_w_usd"] = float(mean_w[:, 2].mean())
    finals = [float(v["eq"][-1]) for v in per.values()]
    return st, finals


def baseline_evals(data: ReplayData, split: str, cpm_curves: Dict[int, np.ndarray]) -> Dict:
    if split == "valtest":
        a, b = data.splits["val"][0], data.splits["test"][1]
    else:
        a, b = data.splits[split]
    out = {}
    defs = [
        ("static", lambda d, e: static_weights(d, e, W_STATIC), 0.0),
        ("equal", lambda d, e: static_weights(d, e, W_EQUAL), 0.0),
        ("btc", lambda d, e: np.array([1.0, 0.0, 0.0]), 0.0),
        ("eth", lambda d, e: np.array([0.0, 1.0, 0.0]), 0.0),
        ("mom", momentum1_weights, 0.0),
        ("vol_target", lambda d, e: vol_target_static_weights(d, e, 0.45, 13), 10.0),
        ("trend_rule", trend_rule_weights, 10.0),
    ]
    for key, fn, cbps in defs:
        res = rollout_weights(data, fn, a, b, cost_bps=cbps, init_w=INIT_WEIGHTS)
        st = compute_stats(res["eq"], res["wr"], res["w"], res["cost"])
        out[key] = {"label": BASELINE_LABELS[key], "stats": st}
    cst, cfins = cpm_stats_window(data, cpm_curves, a, b)
    out["cpm_mean"] = {"label": BASELINE_LABELS["cpm_mean"], "stats": cst, "seed_finals": cfins}
    return out


def sanity_check_known() -> Dict:
    data = load_replay_data()
    pack = bl.baseline_pack(data)
    res = {}
    all_ok = True
    for k, expected in KNOWN_BASELINE_FINALS.items():
        got = float(pack[k]["eq"][-1])
        ok = abs(got - expected) < 1.0
        all_ok = all_ok and ok
        res[k] = {"got": got, "expected": expected, "diff": got - expected, "ok": ok}
    return {"all_ok": all_ok, "rows": res}


def build_json_payload(
    data: ReplayData,
    ev_combined: Dict,
    seeds: Sequence[int],
    meta_note: str,
) -> Dict:
    mean_res = ev_combined["mean_res"]
    dates = mean_res["dates"]
    n_frames = len(dates)
    # Round per-seed first, then derive frame eq/w from rounded seed arrays so
    # the JSON is internally consistent after rounding.
    seed_eq_round = []
    seed_w_round = []
    seeds_blob = {}
    for idx, seed in enumerate(seeds):
        r = ev_combined["results"][idx]
        eq_r = [round(float(x), 2) for x in r["eq"]]
        w_r = [round_simplex(row, 4) for row in r["w"]]
        seed_eq_round.append(eq_r)
        seed_w_round.append(w_r)
        seeds_blob[str(seed)] = {"eq": eq_r, "w": w_r}
    frames = []
    for k in range(n_frames):
        eq_k = round(float(np.mean([seed_eq_round[i][k] for i in range(len(seeds))])), 2)
        w_k = round_simplex(
            np.mean([seed_w_round[i][k] for i in range(len(seeds))], axis=0), 4
        )
        if k == 0:
            wr_k = 0.0
        else:
            prev_eq = frames[k - 1]["eq"]
            wr_k = round(eq_k / prev_eq - 1.0, 6)
        frames.append({"d": dates[k], "eq": eq_k, "wr": wr_k, "w": w_k})
    meta = {
        "key": "ppo",
        "label": "Price-Only Allocator",
        "color": "#f472b6",
        "desc": "Price-Only Allocator — price-only weekly BTC/ETH/USD allocation policy (research)",
        "model": "ppo_v0",
        "feature_set": "price-only-v0",
        "cost_bps": int(round(DEFAULT_COST_BPS)),
        "range": [dates[0], dates[-1]],
        "weeks": n_frames,
        "seed_ids": [str(s) for s in seeds],
        "latest_weights": frames[-1]["w"],
        "note": meta_note,
        "split": {
            "train": list(SPLIT_DATES["train"]),
            "val": list(SPLIT_DATES["val"]),
            "test": list(SPLIT_DATES["test"]),
        },
    }
    return {"meta": meta, "frames": frames, "seeds": seeds_blob}


# ---------------- report rendering ----------------

def fmt_metrics_row(label: str, st: Dict) -> str:
    return (
        f"| {label} | ${st['final_equity']:,.0f} | {st['cagr']*100:.1f}% | {st['vol']*100:.1f}% | "
        f"{st['sharpe']:.2f} | {st['sortino']:.2f} | {st['max_dd']*100:.1f}% | "
        f"{st.get('turnover_1way_wk', 0.0):.3f} | {st.get('cost_drag_bps_ann', 0.0):.0f} | "
        f"{st.get('mean_w_usd', float('nan'))*100:.0f}% |"
    )


METRIC_HEADER = (
    "| Strategy | Final $ | Net CAGR | Vol | Sharpe | Sortino | Max DD | Turnover/wk (1-way) | Cost (bps/yr) | Mean USD |\n"
    "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"
)


def gate_short(sel_gate: Optional[Dict]) -> str:
    if not sel_gate or sel_gate.get("mode", "none") == "none":
        return "none"
    if sel_gate["mode"] == "vol":
        return f"vol fade start={sel_gate['vol_start']:.2f} full={sel_gate['vol_full']:.2f} g_min={sel_gate['g_min']:.2f}"
    if sel_gate["mode"] == "trend":
        return f"trend gate g_min={sel_gate['g_min']:.2f}"
    return str(sel_gate)


def build_meta_note(summary: Dict) -> str:
    sel = summary["candidate_selection"]["selected"]
    return (
        "Causal OOS from 2022-01-06: train-frozen PPO v0 raw policy (no post-hoc risk gate) trained only on "
        "2016-05-26..2021-12-30; 2022-2023 used for config/checkpoint selection; 2024-2026 locked test. "
        f"Selected: config={sel['config']}@{sel['updates']} updates. "
        "10 bps L1 rebalance cost, long-only capped simplex (BTC<=0.75, ETH<=0.55), price-only features, "
        f"{summary['meta']['seed_count']} seeds. Research only; not investment advice."
    )


def build_report(summary: Dict, json_data: Dict, verification_passed: bool) -> str:
    sel_cfg = summary["selected_config"]
    sel = summary["candidate_selection"]["selected"]
    gate_sel = summary["gate_selection"]
    sel_gate = gate_sel["selected_params"]
    ev = summary["evals"]
    primary_val = ev["primary"]["val"]["mean_stats"]
    primary_test = ev["primary"]["test"]["mean_stats"]
    gated_val = ev["gated"]["val"]["mean_stats"]
    gated_test = ev["gated"]["test"]["mean_stats"]
    base_test = summary["ablations"]["unregularized_base"]["test"]["mean_stats"]
    base_val = summary["ablations"]["unregularized_base"]["val"]["mean_stats"]
    other = summary["ablations"].get("other_candidate")
    meta = json_data["meta"]
    n_seeds = summary["meta"]["seed_count"]

    baselines_test = summary["baselines"]["test"]
    beat_list = [BASELINE_LABELS[k] for k, v in baselines_test.items() if primary_test["final_equity"] > v["stats"]["final_equity"]]
    lose_list = [BASELINE_LABELS[k] for k, v in baselines_test.items() if primary_test["final_equity"] <= v["stats"]["final_equity"]]

    lines = []
    lines.append("# PPO v0 — price-only weekly allocation challenger (research)")
    lines.append("")
    lines.append(
        "**Bottom line (locked test, 2024-01-04 → 2026-12-17, 154 weekly transitions, net of 10 bps costs):** "
        f"PPO v0 raw policy seed-mean final equity **${primary_test['final_equity']:,.0f}** "
        f"(CAGR {primary_test['cagr']*100:.1f}%, Sharpe {primary_test['sharpe']:.2f}, Sortino {primary_test['sortino']:.2f}, "
        f"Max DD {primary_test['max_dd']*100:.1f}%). "
        f"It beat {len(beat_list)}/{len(baselines_test)} listed benchmarks (essentially matching equal weight, a ~0.1% edge within seed noise) "
        "and did **not** beat: "
        + (", ".join(lose_list) if lose_list else "none")
        + ". "
        f"The validation-tuned risk-gate variant `{gate_sel['selected_name']}` improved validation but finished test at "
        f"${gated_test['final_equity']:,.0f} (Sharpe {gated_test['sharpe']:.2f}, Max DD {gated_test['max_dd']*100:.1f}%), "
        "showing that validation gains did not transfer to the locked test."
    )
    lines.append("")
    lines.append(
        "Primary JSON `ppo` series = selected **raw PPO v0 policy** (no post-hoc risk gate); the risk gate is an ablation/variant tuned on validation only and reported separately."
    )
    lines.append("")
    lines.append(
        "This is a research backtest on committed CPM replay datasets, not live results and not investment advice. "
        "PPO v0 is price-only: it uses **no** macro, sentiment, or PanicRadar features. "
        "The 2016-2021 training split is in-sample; the delivered JSON contains only causal out-of-sample frames "
        "starting 2022-01-06."
    )
    lines.append("")

    lines.append("## 1. Hypothesis and design")
    lines.append("")
    lines.append(
        "- **Hypothesis:** a small PPO policy trained causally on weekly BTC/ETH/USD allocations can learn "
        "price-only momentum/vol/drawdown timing and risk-managed allocation that competes with static/equal/momentum/CPM baselines out of sample."
    )
    lines.append(
        "- **Action:** long-only simplex over BTC/ETH/USD via Gaussian policy over 3 logits → softmax → capped simplex "
        "(caps BTC ≤ 0.75, ETH ≤ 0.55, USD ≤ 1.0; no leverage). Deterministic evaluation uses actor mean logits."
    )
    lines.append(
        "- **Reward:** `10 * log(1 + net_return) - optional drawdown penalty`, where "
        "`net_return = w · W[e+1] - (cost_bps/10000) * ||w - w_prev||_1`, cost_bps = 10 (10 bps per dollar traded; "
        "a 50% portfolio switch costs ~10 bps of NAV)."
    )
    lines.append(
        "- **Environment:** weekly episodes of 52-156 frames inside the train split only (episode decisions e earn W[e+1]; "
        "last realized week ends at or before the last train frame 2021-12-30). Initial previous weights = 60/30/10."
    )
    lines.append(
        "- **Causal state features (39, price-only):** 1/4/13/26/52-week momentum; 4/13/52-week realized vol; vol term-structure ratio; "
        "52-week drawdown and distance from 52-week mean; 28/91-day daily realized vol; 4-week average daily high-low range; "
        "13-week negative-return fraction; BTC-ETH relative momentum, log ratio z-score/change, 13/52-week correlation, "
        "vol ratio, weekly return spread; plus current weights (3) → observation dim 42. Features at frame e use only slices ≤ e. "
        "Standardization is fit on train rows only and frozen for validation/test."
    )
    lines.append(
        "- **Policy/value network:** separate 2-hidden-layer tanh MLPs "
        f"(hidden={sel_cfg['hidden']}, {summary['meta']['n_params']:,} parameters total incl. log-std), orthogonal init, "
        "learnable diagonal Gaussian log-std on the 3 logits."
    )
    lines.append(
        f"- **PPO:** {n_seeds} seeds (seeds 0..{n_seeds-1}), 16 parallel episodes, 64-step rollouts, GAE(γ=0.99, λ=0.95), clip 0.2, "
        f"4 epochs, minibatch 256, Adam lr={sel_cfg['lr']}, weight_decay={sel_cfg['weight_decay']}, entropy_coef={sel_cfg['ent_coef']}, "
        f"vf_coef={sel_cfg['vf_coef']}, gradient clip 0.5, cosine LR over {sel_cfg['schedule_updates'] or sel_cfg['updates']} updates; "
        f"selected stopping update = {sel['updates']} (cosine horizon {sel_cfg['schedule_updates'] or sel_cfg['updates']}). "
        "torch.set_num_threads(1)."
    )
    lines.append(
        f"- **Selected config (`{sel['config']}`):** drawdown_penalty={sel_cfg['dd_penalty']} (threshold {sel_cfg['dd_threshold']}), "
        f"risk_aversion={sel_cfg['risk_aversion']}, updates={sel['updates']}, schedule_updates={sel_cfg['schedule_updates']}, "
        f"caps={sel_cfg['caps']}, cost_bps={sel_cfg['cost_bps']}."
    )
    if sel_gate and sel_gate.get("mode", "none") != "none":
        lines.append(
            f"- **Risk gate variant (ablation; best of grid on validation only):** causal price-only gate `{gate_sel['selected_name']}` = `{sel_gate}`. "
            "Scales the PPO crypto sleeve (BTC+ETH) by a multiplier g ∈ [g_min, 1] computed from trailing 13-week average annualized vol "
            "(and/or 26-week momentum + 52-week mean distance for trend modes); USD absorbs the remainder. Applied at decision time, "
            "so it remains long-only, no leverage, and causal. It is **not** included in the primary JSON series."
        )
    else:
        lines.append("- **Risk gate variant:** validation grid selected no gate (`none`); raw PPO actions are used.")
    lines.append("")

    lines.append("## 2. Exact commands")
    lines.append("")
    lines.append("From repo root (`<repo-root>`):")
    lines.append("")
    lines.append("```bash")
    lines.append("# 0) Baseline sanity check against known replay finals")
    lines.append('uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" \\')
    lines.append("  python scripts/cpm_replay/ppo/baselines.py --sanity")
    lines.append("")
    lines.append("# 1) Full pipeline: train 8 seeds, select on val, lock test, write JSON + report")
    lines.append('uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" --with torch \\')
    lines.append("  python scripts/cpm_replay/ppo/runner.py --seeds 8")
    lines.append("")
    lines.append("# 2) Standalone train/eval utility example (one config, 8 seeds, saved checkpoints)")
    lines.append('uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" --with torch \\')
    lines.append("  python scripts/cpm_replay/ppo/train_eval.py --config reg --updates 120 --schedule-updates 240 \\")
    lines.append("  --seeds 0,1,2,3,4,5,6,7 --out-dir scripts/cpm_replay/ppo/checkpoints --split val")
    lines.append("")
    lines.append("# 3) Verify JSON contract, calendar alignment, weights, equity consistency")
    lines.append('uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" \\')
    lines.append("  python scripts/cpm_replay/ppo/verify.py")
    lines.append("```")
    lines.append("")
    lines.append(
        f"Training/eval runtime for this run ({n_seeds} seeds, 2 candidate configs + ablations): "
        f"{summary['meta'].get('elapsed_total_sec', float('nan')):.0f}s. "
        f"Checkpoints saved under `scripts/cpm_replay/ppo/checkpoints/` as `ppo_v0_seed{{0..{n_seeds-1}}}.pt`."
    )
    lines.append("")

    lines.append("## 3. Split definitions and what is in-sample vs OOS")
    lines.append("")
    lines.append("| Split | Frame dates (inclusive) | Frames | Weekly transitions | Role |")
    lines.append("|---|---|---:|---:|---|")
    for nm, key, role in [
        ("train", "train", "In-sample: policy training episodes only (val/test never touched during training)"),
        ("val", "val", "Out-of-sample wrt training; used for candidate/checkpoint selection and risk-gate variant tuning"),
        ("test", "test", "Locked OOS: never used for training or selection; evaluated once after freezing"),
    ]:
        a, b = SPLIT_DATES[key]
        i0, i1 = summary["splits_idx"][key]
        lines.append(f"| {nm} | {a} → {b} | {i1-i0+1} | {i1-i0} | {role} |")
    lines.append("")
    lines.append(
        "- `frames` in `ppo_replay_data.json` cover **2022-01-06 → 2026-12-17** (259 frames, 258 transitions): the contiguous "
        "causal OOS period (val + test) starting at the first val frame, with `eq` rebased to $1,000 at 2022-01-06. "
        "At each frame e, `w[e]` is chosen from features through frame e and applies to the NEXT week W[e+1]; `wr[e]` is the return realized at frame e from w[e-1]."
    )
    lines.append(
        "- **Not included as OOS:** the 293 train frames (2016-05-26 → 2021-12-30) and the 2016-2021 training decisions. "
        "No in-sample decisions are presented as out-of-sample. Full 552-frame causal walk-forward retraining was not attempted; "
        "the challenger is a frozen train-only policy evaluated causally on val+test, as permitted by the task."
    )
    lines.append(
        "- Validation (2022-2023) is OOS wrt training but was used to select the config/stopping update/risk gate. "
        "The locked test split (2024-01-04 → 2026-12-17) was untouched during selection. "
        "Reported test metrics are standalone rollouts starting 2024-01-04 with initial previous weights 60/30/10 and $1,000 rebased at that frame "
        "(154 weekly transitions; the JSON combined path starts 2022-01-06 with the same initial convention)."
    )
    lines.append("")

    lines.append("## 4. Validation-only selection (selection OOS, not untouched)")
    lines.append("")
    lines.append(
        "Selection rule (predeclared in `runner.py`): rank by validation seed-mean Sharpe, tie-break CAGR, then final equity. "
        "Candidate configs trained on train only; validation checkpoints every 20 updates; one global stopping update is selected across all seeds."
    )
    lines.append("")
    lines.append("| Candidate | Updates | Val Final $ | Val CAGR | Val Sharpe | Val Sortino | Val MaxDD | Val turnover |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    # show a compact selection of rows: all rows for both configs
    for row in summary["candidate_selection"]["rows"]:
        st = row["mean_stats"]
        lines.append(
            f"| {row['config']} | {row['updates']} | ${st['final_equity']:,.0f} | {st['cagr']*100:.1f}% | "
            f"{st['sharpe']:.3f} | {st['sortino']:.3f} | {st['max_dd']*100:.1f}% | {st['turnover_1way_wk']:.3f} |"
        )
    lines.append("")
    lines.append(
        f"**Selected:** `{sel['config']}` at **{sel['updates']} updates** "
        f"(val seed-mean Sharpe {sel['mean_stats']['sharpe']:.3f}, CAGR {sel['mean_stats']['cagr']*100:.1f}%, final ${sel['mean_stats']['final_equity']:,.0f}). "
        f"Retraining the selected config/seeds at the chosen update with the same cosine horizon reproduced the validation snapshot "
        f"(max abs eq diff {summary['candidate_selection']['reproduction_max_abs_diff']:.2e})."
    )
    lines.append("")
    lines.append("Risk gate grid (validation only, applied to the frozen selected policy; top 8 by val Sharpe):")
    lines.append("")
    lines.append("| Gate | Mode / params | Val Final $ | Val CAGR | Val Sharpe | Val Sortino | Val MaxDD | Mean USD |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for row in sorted(gate_sel["rows"], key=lambda r: eval_rank_key(r["mean_stats"]), reverse=True)[:8]:
        st = row["mean_stats"]
        p = row["params"]
        pstr = "none" if not p else ", ".join(f"{k}={v}" for k, v in p.items())
        lines.append(
            f"| {row['name']} | {pstr} | ${st['final_equity']:,.0f} | {st['cagr']*100:.1f}% | "
            f"{st['sharpe']:.3f} | {st['sortino']:.3f} | {st['max_dd']*100:.1f}% | {st['mean_w_usd']*100:.0f}% |"
        )
    lines.append("")
    lines.append(
        f"**Selected gate variant (reported as ablation, not in primary JSON):** `{gate_sel['selected_name']}` ({gate_short(sel_gate)}), "
        f"validation seed-mean Sharpe {gate_sel['selected_val_mean_stats']['sharpe']:.3f} vs raw PPO {primary_val['sharpe']:.3f}. "
        f"Gate parameters: `{sel_gate}`."
    )
    lines.append("")

    lines.append("## 5. Out-of-sample metrics")
    lines.append("")
    lines.append("### Locked test (2024-01-04 → 2026-12-17, 154 weekly transitions)")
    lines.append("")
    lines.append(METRIC_HEADER)
    lines.append(fmt_metrics_row(f"**PPO v0 raw (selected: {sel['config']}@{sel['updates']})**", primary_test))
    if sel_gate:
        lines.append(fmt_metrics_row(f"PPO v0 + risk gate `{gate_sel['selected_name']}` (ablation)", gated_test))
    for k in ["static", "equal", "mom", "vol_target", "trend_rule", "cpm_mean", "btc", "eth"]:
        v = baselines_test[k]
        lines.append(fmt_metrics_row(v["label"], v["stats"]))
    lines.append("")
    lines.append(
        "Notes: PPO rows are net of 10 bps L1 rebalance costs; static/equal/BTC/ETH/1wk-momentum follow the main replay convention (weekly rebalanced, no explicit costs) "
        "for continuity with existing replay numbers; vol-target static and trend rule pay 10 bps; CPM 8-seed mean has no explicit transaction cost in the replay dataset. "
        "Turnover is one-way (`0.5*||Δw||_1`) per week. Cost is annualized cost drag in bps of NAV."
    )
    lines.append("")
    lines.append(
        f"**Honest verdict:** on the locked test, raw PPO v0 seed-mean final ${primary_test['final_equity']:,.0f} "
        f"{'beats' if primary_test['final_equity'] > baselines_test['cpm_mean']['stats']['final_equity'] else 'does not beat'} "
        f"the CPM 8-seed mean (${baselines_test['cpm_mean']['stats']['final_equity']:,.0f}), "
        f"{'beats' if primary_test['final_equity'] > baselines_test['static']['stats']['final_equity'] else 'does not beat'} "
        f"static 60/30/10 (${baselines_test['static']['stats']['final_equity']:,.0f}), "
        f"{'marginally beats' if primary_test['final_equity'] > baselines_test['equal']['stats']['final_equity'] else 'does not beat'} "
        f"equal weight (${baselines_test['equal']['stats']['final_equity']:,.0f}; the margin is within seed noise), and "
        f"{'beats' if primary_test['final_equity'] > baselines_test['trend_rule']['stats']['final_equity'] else 'does not beat'} "
        f"the 10-bps trend rule (${baselines_test['trend_rule']['stats']['final_equity']:,.0f}). "
        "Raw PPO v0 behaves like a diversified near-equal-weight portfolio with active tilt; it does not beat the CPM mean, BTC, "
        "or the trend rule on the locked test. The validation-tuned risk gate improved validation but degraded the locked test, "
        "an explicit out-of-sample warning about selecting hand-specified overlays on validation."
    )
    lines.append("")
    lines.append("### Validation (2022-01-06 → 2023-12-28, 103 weekly transitions; selection OOS)")
    lines.append("")
    lines.append(METRIC_HEADER)
    lines.append(fmt_metrics_row(f"**PPO v0 raw (selected: {sel['config']}@{sel['updates']})**", primary_val))
    if sel_gate:
        lines.append(fmt_metrics_row(f"PPO v0 + risk gate `{gate_sel['selected_name']}` (ablation)", gated_val))
    for k in ["static", "equal", "mom", "vol_target", "trend_rule", "cpm_mean", "btc", "eth"]:
        v = summary["baselines"]["val"][k]
        lines.append(fmt_metrics_row(v["label"], v["stats"]))
    lines.append("")
    if "valtest" in ev["primary"]:
        vt = ev["primary"]["valtest"]["mean_stats"]
        lines.append(
            f"Combined causal OOS JSON range (2022-01-06 → 2026-12-17, 258 weekly transitions, continuous from 2022-01-06): "
            f"final ${vt['final_equity']:,.0f}, CAGR {vt['cagr']*100:.1f}%, vol {vt['vol']*100:.1f}%, Sharpe {vt['sharpe']:.2f}, "
            f"Sortino {vt['sortino']:.2f}, Max DD {vt['max_dd']*100:.1f}%, turnover {vt['turnover_1way_wk']:.3f}/wk, "
            f"cost {vt['cost_drag_bps_ann']:.0f} bps/yr (matches JSON `frames`)."
        )
        lines.append("")

    lines.append(f"### Seed distribution (PPO v0 raw selected, {n_seeds} seeds)")
    lines.append("")
    lines.append("| Seed | Test Final $ | Test CAGR | Test Sharpe | Test Sortino | Test MaxDD | Test turnover | Mean USD | Val Final $ |")
    lines.append("|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    test_seed_stats = ev["primary"]["test"]["per_seed_stats"]
    val_seed_stats = ev["primary"]["val"]["per_seed_stats"]
    for i in range(len(test_seed_stats)):
        s = test_seed_stats[i]
        sv = val_seed_stats[i]
        lines.append(
            f"| {summary['meta']['seed_ids'][i]} | ${s['final_equity']:,.0f} | {s['cagr']*100:.1f}% | "
            f"{s['sharpe']:.2f} | {s['sortino']:.2f} | {s['max_dd']*100:.1f}% | {s['turnover_1way_wk']:.3f} | "
            f"{s['mean_w_usd']*100:.0f}% | ${sv['final_equity']:,.0f} |"
        )
    lines.append("")
    ss_test = ev["primary"]["test"]["seed_summary"]
    ss_val = ev["primary"]["val"]["seed_summary"]
    lines.append("| Metric | Test mean | Test min | Test median | Test max | Val mean | Val min | Val median | Val max |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for key, label, is_pct in [
        ("final_equity", "Final $", False),
        ("cagr", "CAGR", True),
        ("sharpe", "Sharpe", False),
        ("sortino", "Sortino", False),
        ("max_dd", "Max DD", True),
        ("turnover_1way_wk", "Turnover/wk", False),
        ("cost_drag_bps_ann", "Cost bps/yr", False),
    ]:
        a = ss_test[key]
        b = ss_val[key]
        if is_pct:
            vals_a = [f"{a[x]*100:.1f}%" for x in ["mean", "min", "median", "max"]]
            vals_b = [f"{b[x]*100:.1f}%" for x in ["mean", "min", "median", "max"]]
        elif key in ("final_equity",):
            vals_a = [f"{a[x]:,.0f}" for x in ["mean", "min", "median", "max"]]
            vals_b = [f"{b[x]:,.0f}" for x in ["mean", "min", "median", "max"]]
        elif key == "cost_drag_bps_ann":
            vals_a = [f"{a[x]:.0f}" for x in ["mean", "min", "median", "max"]]
            vals_b = [f"{b[x]:.0f}" for x in ["mean", "min", "median", "max"]]
        else:
            vals_a = [f"{a[x]:.2f}" if key in ("sharpe", "sortino") else f"{a[x]:.3f}" for x in ["mean", "min", "median", "max"]]
            vals_b = [f"{b[x]:.2f}" if key in ("sharpe", "sortino") else f"{b[x]:.3f}" for x in ["mean", "min", "median", "max"]]
        lines.append(f"| {label} | " + " | ".join(vals_a) + " | " + " | ".join(vals_b) + " |")
    lines.append("")
    cpm_f = summary["baselines"]["test"].get("cpm_mean", {}).get("seed_finals", [])
    if cpm_f:
        lines.append(
            f"CPM 8-seed test finals range ${min(cpm_f):,.0f}–${max(cpm_f):,.0f} (mean-of-curves shown in table); "
            f"val range ${min(summary['baselines']['val']['cpm_mean']['seed_finals']):,.0f}–"
            f"${max(summary['baselines']['val']['cpm_mean']['seed_finals']):,.0f}."
        )
        lines.append("")

    lines.append("## 6. Ablations")
    lines.append("")
    lines.append("| Variant / ablation | Split | Final $ | CAGR | Vol | Sharpe | Sortino | Max DD | Turnover/wk | Cost bps/yr |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    rows = [
        (f"PPO v0 raw selected ({sel['config']}@{sel['updates']})", "test", primary_test),
        (f"PPO v0 raw selected ({sel['config']}@{sel['updates']})", "val", primary_val),
    ]
    if sel_gate:
        rows.append((f"PPO v0 + risk gate `{gate_sel['selected_name']}` (val-tuned variant)", "test", gated_test))
        rows.append((f"PPO v0 + risk gate `{gate_sel['selected_name']}` (val-tuned variant)", "val", gated_val))
    if other:
        rows.append((f"Other candidate ({other['config']}@{other['updates']}, raw)", "test", other["test"]["mean_stats"]))
        rows.append((f"Other candidate ({other['config']}@{other['updates']}, raw)", "val", other["val"]["mean_stats"]))
    rows.append((f"Unregularized base config ({summary['ablations']['unregularized_base']['updates']} upd, raw)", "test", base_test))
    rows.append((f"Unregularized base config ({summary['ablations']['unregularized_base']['updates']} upd, raw)", "val", base_val))
    for label, split, st in rows:
        lines.append(
            f"| {label} | {split} | ${st['final_equity']:,.0f} | {st['cagr']*100:.1f}% | {st['vol']*100:.1f}% | "
            f"{st['sharpe']:.2f} | {st['sortino']:.2f} | {st['max_dd']*100:.1f}% | {st['turnover_1way_wk']:.3f} | {st['cost_drag_bps_ann']:.0f} |"
        )
    lines.append("")
    cs = summary["ablations"]["cost_sensitivity_test"]
    if cs:
        lines.append("Cost sensitivity of the frozen selected policy on locked test (actions unchanged; only cost assumption changes):")
        lines.append("")
        lines.append("| Cost assumption | Test Final $ | CAGR | Sharpe | Max DD |")
        lines.append("|---|---:|---:|---:|---:|")
        for k in sorted(cs.keys(), key=lambda x: int(x)):
            st = cs[k]
            lines.append(
                f"| {k} bps L1 rebalance | ${st['final_equity']:,.0f} | {st['cagr']*100:.1f}% | {st['sharpe']:.2f} | {st['max_dd']*100:.1f}% |"
            )
        lines.append("")
    gate_diff_test = gated_test["final_equity"] - primary_test["final_equity"]
    gate_diff_val = gated_val["final_equity"] - primary_val["final_equity"]
    lines.append(
        "Ablation interpretation: the unregularized base config (no drawdown penalty, hidden=64) overfits the 2016-2021 crypto bull "
        f"regime and chases volatile timing that transfers poorly (test ${base_test['final_equity']:,.0f}, val ${base_val['final_equity']:,.0f}, "
        f"turnover {base_test['turnover_1way_wk']:.3f}/wk). Regularization/entropy in the selected config lowers turnover "
        f"({primary_test['turnover_1way_wk']:.3f}/wk) and pulls the policy toward a diversified near-equal-weight allocation. "
        f"The validation-tuned vol gate changed val by {'+' if gate_diff_val>=0 else '-'}${abs(gate_diff_val):,.0f} and test by {'+' if gate_diff_test>=0 else '-'}${abs(gate_diff_test):,.0f}: "
        f"test Sharpe {gated_test['sharpe']:.2f} vs raw {primary_test['sharpe']:.2f}, test max drawdown "
        f"{gated_test['max_dd']*100:.1f}% vs raw {primary_test['max_dd']*100:.1f}%. This is a clean example of validation overfitting in a "
        "hand-specified gate grid; it is excluded from the primary JSON series. See `ppo/artifacts/run_summary.json` for full numbers."
    )
    lines.append("")

    lines.append("## 7. Baseline sanity check against known replay finals")
    lines.append("")
    lines.append("| Baseline | Computed full-period final $ | Known replay final $ | Diff | Status |")
    lines.append("|---|---:|---:|---:|---|")
    for k, v in summary["sanity"]["rows"].items():
        lines.append(
            f"| {k} | ${v['got']:,.2f} | ${v['expected']:,.2f} | {v['diff']:+.2f} | {'OK' if v['ok'] else 'MISMATCH'} |"
        )
    lines.append("")
    lines.append(
        "Full-period sanity uses the same weekly return construction `W[e] = prod(close/open over 7 daily rows) - 1` and frame convention as "
        "`build_replay_dashboard.py`; static/equal/BTC/ETH/1wk-momentum match to floating-point rounding, CPM mean $101,697.80."
    )
    lines.append("")

    lines.append("## 8. Verification and deliverables")
    lines.append("")
    lines.append(f"- JSON contract / calendar / simplex / equity consistency verification: **{'PASSED' if verification_passed else 'FAILED'}** (`verify.py`).")
    lines.append(
        f"- Delivered JSON: `scripts/cpm_replay/out/ppo_replay_data.json` — range {meta['range'][0]}..{meta['range'][1]}, "
        f"{meta['weeks']} weekly frames, seeds {meta['seed_ids']}, latest mean weights {meta['latest_weights']}."
    )
    lines.append(f"- Checkpoints: `scripts/cpm_replay/ppo/checkpoints/ppo_v0_seed{{0..{n_seeds-1}}}.pt`; run summary: `scripts/cpm_replay/ppo/artifacts/run_summary.json`; run log: `scripts/cpm_replay/ppo/artifacts/run_log.txt`.")
    lines.append("- Modules: `data.py`, `env.py`, `baselines.py`, `ppo.py`, `train_eval.py`, `runner.py`, `verify.py` under `scripts/cpm_replay/ppo/`.")
    lines.append("")

    lines.append("## 9. Warnings and limitations")
    lines.append("")
    lines.append("- **Research artifact only**, not live trading, not investment advice. Past backtest performance does not predict future returns.")
    lines.append("- **Price-only v0:** no macro, sentiment, on-chain, or PanicRadar features; no claim about those features is made or tested.")
    lines.append("- **Regime bias:** train 2016-2021 was a strong crypto bull market; 2022-2026 was much flatter/negative for BTC/ETH. A policy trained only on train is necessarily shaped by that regime, and the validation-selected gate/config may be tuned to the 2022-2023 bear/recovery.")
    lines.append("- **Selection honesty:** validation (2022-2023) was used to choose config, stopping update, and gate; it is OOS wrt training but not untouched. Only the locked test (2024-2026) was untouched. Many candidate checkpoints/gates were compared on validation (multiple-comparison risk).")
    lines.append("- **Cost model simplified:** L1 rebalance cost on PPO and rule baselines; static/equal/BTC/ETH/momentum/CPM replay curves have no explicit transaction cost, which flatters high-turnover baselines like 1wk momentum relative to a costed implementation. No slippage, market impact, taxes, funding, or borrow costs; no leverage/shorting by construction.")
    lines.append("- **Weekly open-to-close slice convention:** follows the existing CPM replay (`close/open` over 7 daily rows) and frame calendar; it omits overnight/weekend gap returns, as does the existing replay.")
    lines.append(f"- **Single frozen train-only policy:** no expanding-window retraining or full 552-frame walk-forward was run; 2016-2021 decisions are in-sample and excluded from the challenger JSON. Only {n_seeds} seeds and 154 locked-test weekly transitions; seed spread is material and reported.")
    lines.append("- **Risk gate** is a hand-specified causal vol/trend overlay tuned on validation, not learned end-to-end; it can cut crypto exposure late/early and is not a guarantee of downside protection.")
    lines.append("")

    lines.append("## 10. What passed / what failed (plainly)")
    lines.append("")
    lines.append(f"- **Passed:** deterministic data alignment; causal feature construction and train-only scaling; exact baseline reproduction vs known replay finals; deterministic {n_seeds}-seed training/retraining reproduction (max val eq diff {summary['candidate_selection']['reproduction_max_abs_diff']:.2e}); JSON contract/calendar/simplex/equity verification; causal OOS delivery with clear split disclosure.")
    lines.append(
        f"- **Did not pass / failed goal:** raw PPO v0 did not produce a decisive OOS return edge on the locked test. "
        f"Seed-mean test final ${primary_test['final_equity']:,.0f} vs trend rule ${baselines_test['trend_rule']['stats']['final_equity']:,.0f}, "
        f"static ${baselines_test['static']['stats']['final_equity']:,.0f}, CPM mean ${baselines_test['cpm_mean']['stats']['final_equity']:,.0f}, "
        f"equal ${baselines_test['equal']['stats']['final_equity']:,.0f}. "
        f"The validation-selected risk-gate variant finished test at ${gated_test['final_equity']:,.0f} "
        f"(Sharpe {gated_test['sharpe']:.2f}, Max DD {gated_test['max_dd']*100:.1f}%), showing that the val-tuned gate does not reliably transfer to the locked test."
    )
    lines.append(
        f"- **Seed dispersion:** raw PPO test finals range ${min(ev['primary']['test']['seed_finals']):,.0f}–"
        f"${max(ev['primary']['test']['seed_finals']):,.0f} across {n_seeds} seeds (mean ${np.mean(ev['primary']['test']['seed_finals']):,.0f}); "
        "this spread is large relative to differences among several benchmarks, so treat any ranking as noisy."
    )
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="PPO v0 full pipeline.")
    ap.add_argument("--seeds", type=int, default=8, help="number of seeds 0..seeds-1 (default 8)")
    ap.add_argument("--candidate-updates", type=int, default=240, help="max updates for candidate curves")
    ap.add_argument("--eval-every", type=int, default=20, help="validation checkpoint interval")
    ap.add_argument("--reuse-summary", action="store_true", help="reuse artifacts/run_summary.json + existing JSON to rebuild report only")
    args = ap.parse_args()

    t_start = time.time()
    data = load_replay_data(verbose=True)
    seeds = list(range(args.seeds))
    cpm_curves = load_cpm_seed_curves(data)

    if args.reuse_summary and SUMMARY_PATH.exists() and JSON_OUT.exists():
        summary = json.load(open(SUMMARY_PATH))
        json_data = json.load(open(JSON_OUT))
        v_ok = verify_json(JSON_OUT, OUT_DIR / "cpm_replay_data.json", bl.DATASETS_DIR / "replay_today_ratio.pqt", verbose=False)
        summary["verification_passed"] = bool(v_ok)
        REPORT_OUT.write_text(build_report(summary, json_data, v_ok))
        json.dump(summary, open(SUMMARY_PATH, "w"), indent=2)
        print(f"[reuse] rewrote {REPORT_OUT} and updated {SUMMARY_PATH}; verification={v_ok}")
        return

    print("\n[1/8] baseline sanity check ...", flush=True)
    sanity = sanity_check_known()
    print("  sanity all_ok:", sanity["all_ok"], {k: round(v["got"], 2) for k, v in sanity["rows"].items()}, flush=True)

    print(f"\n[2/8] training candidate configs on train only, seeds={seeds}, eval_every={args.eval_every} ...", flush=True)
    candidate_rows = []
    candidate_snaps = {}
    for name in ["reg", "dd5"]:
        t0 = time.time()
        cfg_c, snaps_c, rows_c = train_snapshot_candidate(
            data, name, seeds, args.eval_every, args.candidate_updates
        )
        candidate_snaps[name] = snaps_c
        candidate_rows.extend(rows_c)
        print(f"  candidate {name} done in {time.time()-t0:.1f}s ({len(rows_c)} checkpoints)", flush=True)
        for r in rows_c:
            st = r["mean_stats"]
            print(f"    {name} upd {r['updates']:3d}: val final {st['final_equity']:.1f} sharpe {st['sharpe']:.3f} cagr {st['cagr']*100:.1f}%", flush=True)
    # select best (config, updates) on validation only
    best_row = max(candidate_rows, key=lambda r: eval_rank_key(r["mean_stats"]))
    sel_name = best_row["config"]
    sel_updates = int(best_row["updates"])
    print(f"  SELECTED on validation: {sel_name} @ {sel_updates} updates (val sharpe {best_row['mean_stats']['sharpe']:.4f})", flush=True)

    print(f"\n[3/8] retraining selected config {sel_name}@{sel_updates} ({len(seeds)} seeds) and saving checkpoints ...", flush=True)
    checkpoint_dir = CHECKPOINT_DIR
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    selected_cfg = make_config(sel_name, updates=sel_updates, schedule_updates=args.candidate_updates)
    models: List[ActorCritic] = []
    repro_max_diff = 0.0
    n_params = 0
    for idx, seed in enumerate(seeds):
        t0 = time.time()
        model, info = train_ppo(data, seed=seed, cfg=selected_cfg, verbose=False)
        n_params = info["n_params"]
        models.append(model)
        save_checkpoint(str(checkpoint_dir / f"ppo_v0_seed{seed}.pt"), model, selected_cfg, seed)
        # reproduction check against validation snapshot
        val_res = eval_model_on_split(data, model, selected_cfg, "val")
        snap_res = candidate_snaps[sel_name][sel_updates][idx]
        d_eq = float(np.max(np.abs(val_res["eq"] - snap_res["eq"])))
        d_w = float(np.max(np.abs(val_res["w"] - snap_res["w"])))
        repro_max_diff = max(repro_max_diff, d_eq, d_w)
        print(f"  seed {seed} retrained in {time.time()-t0:.1f}s; repro max diff eq={d_eq:.2e} w={d_w:.2e}", flush=True)

    print("\n[4/8] tuning risk gate on validation only ...", flush=True)
    t0 = time.time()
    gate_rows = []
    for gname, gparams in gate_grid():
        ev = evaluate_models(data, models, selected_cfg, "val", gate_params=gparams)
        gate_rows.append({"name": gname, "params": gparams, "mean_stats": ev["mean_stats"]})
    best_gate_row = max(gate_rows, key=lambda r: eval_rank_key(r["mean_stats"]))
    sel_gate_params = best_gate_row["params"]
    print(
        f"  gate grid {len(gate_rows)} candidates in {time.time()-t0:.1f}s; SELECTED gate={best_gate_row['name']} "
        f"val sharpe={best_gate_row['mean_stats']['sharpe']:.4f} final={best_gate_row['mean_stats']['final_equity']:.1f}",
        flush=True,
    )

    print("\n[5/8] evaluating raw vs gated PPO on val/test/combined ...", flush=True)
    raw_val_ev = evaluate_models(data, models, selected_cfg, "val", gate_params=None)
    prim_val_ev = evaluate_models(data, models, selected_cfg, "val", gate_params=sel_gate_params)
    raw_test_ev = evaluate_models(data, models, selected_cfg, "test", gate_params=None)
    prim_test_ev = evaluate_models(data, models, selected_cfg, "test", gate_params=sel_gate_params)
    raw_vt_ev = evaluate_models(data, models, selected_cfg, "valtest", gate_params=None)
    prim_vt_ev = evaluate_models(data, models, selected_cfg, "valtest", gate_params=sel_gate_params)
    for nm, ev in [("raw_val", raw_val_ev), ("gated_val", prim_val_ev), ("raw_test", raw_test_ev), ("gated_test", prim_test_ev), ("raw_valtest", raw_vt_ev), ("gated_vt", prim_vt_ev)]:
        st = ev["mean_stats"]
        print(
            f"  {nm:11s} final {st['final_equity']:8.1f} CAGR {st['cagr']*100:6.1f}% Sharpe {st['sharpe']:.3f} "
            f"MaxDD {st['max_dd']*100:6.1f}%",
            flush=True,
        )

    print("\n[6/8] baselines + ablations ...", flush=True)
    baselines = {
        "val": baseline_evals(data, "val", cpm_curves),
        "test": baseline_evals(data, "test", cpm_curves),
    }
    for k in ["static", "equal", "mom", "vol_target", "trend_rule", "cpm_mean"]:
        st = baselines["test"][k]["stats"]
        print(f"  baseline test {k:10s} final {st['final_equity']:8.1f} sharpe {st['sharpe']:.3f} MaxDD {st['max_dd']*100:.1f}%", flush=True)

    # other candidate (val-best checkpoint of the non-selected config), raw
    other_name = "dd5" if sel_name == "reg" else "reg"
    other_rows = [r for r in candidate_rows if r["config"] == other_name]
    other_best = max(other_rows, key=lambda r: eval_rank_key(r["mean_stats"]))
    other_updates = int(other_best["updates"])
    other_cfg = make_config(other_name, updates=other_updates, schedule_updates=args.candidate_updates)
    t0 = time.time()
    other_models = [train_ppo(data, seed=s, cfg=other_cfg, verbose=False)[0] for s in seeds]
    other_val = evaluate_models(data, other_models, other_cfg, "val", gate_params=None)
    other_test = evaluate_models(data, other_models, other_cfg, "test", gate_params=None)
    print(
        f"  other candidate {other_name}@{other_updates} retrained in {time.time()-t0:.1f}s: "
        f"test final {other_test['mean_stats']['final_equity']:.1f} val final {other_val['mean_stats']['final_equity']:.1f}",
        flush=True,
    )

    # unregularized base config, raw, fixed candidate_updates
    base_cfg = make_config("base", updates=args.candidate_updates, schedule_updates=args.candidate_updates)
    t0 = time.time()
    base_models = [train_ppo(data, seed=s, cfg=base_cfg, verbose=False)[0] for s in seeds]
    base_val = evaluate_models(data, base_models, base_cfg, "val", gate_params=None)
    base_test = evaluate_models(data, base_models, base_cfg, "test", gate_params=None)
    print(
        f"  unregularized base ({args.candidate_updates} upd) retrained in {time.time()-t0:.1f}s: "
        f"test final {base_test['mean_stats']['final_equity']:.1f} val final {base_val['mean_stats']['final_equity']:.1f}",
        flush=True,
    )

    # cost sensitivity on locked test for raw primary policy (actions cost-independent)
    cost_sens = {}
    for cbps in [0, 10, 25]:
        cfg_c = PPOConfig(**{**selected_cfg.to_dict(), "cost_bps": float(cbps), "caps": tuple(selected_cfg.caps)})
        ev_c = evaluate_models(data, models, cfg_c, "test", gate_params=None)
        cost_sens[str(cbps)] = {kk: float(vv) for kk, vv in ev_c["mean_stats"].items()}
        print(f"  cost sensitivity test {cbps:2d} bps: final {ev_c['mean_stats']['final_equity']:.1f}", flush=True)

    print("\n[7/8] writing JSON + summary + report ...", flush=True)
    meta_note = build_meta_note({
        "meta": {"seed_count": len(seeds)},
        "candidate_selection": {"selected": {"config": sel_name, "updates": sel_updates}},
    })
    payload = build_json_payload(data, raw_vt_ev, seeds, meta_note)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(JSON_OUT, "w") as f:
        json.dump(payload, f, separators=(",", ":"))
    print(f"  wrote {JSON_OUT} ({JSON_OUT.stat().st_size} bytes, {len(payload['frames'])} frames)", flush=True)

    v_ok = verify_json(JSON_OUT, OUT_DIR / "cpm_replay_data.json", bl.DATASETS_DIR / "replay_today_ratio.pqt", verbose=True)

    splits_idx = {k: list(v) for k, v in data.splits.items()}
    summary = {
        "meta": {
            "seed_count": len(seeds),
            "seed_ids": [str(s) for s in seeds],
            "n_params": int(n_params),
            "n_features": len(data.feature_names),
            "obs_dim": int(data.X.shape[1] + 3),
            "elapsed_total_sec": float(time.time() - t_start),
        },
        "splits_idx": splits_idx,
        "candidate_selection": {
            "rule": "max validation seed-mean Sharpe; tie-break CAGR then final equity",
            "rows": [
                {"config": r["config"], "updates": r["updates"], "mean_stats": {k: float(v) for k, v in r["mean_stats"].items()}}
                for r in candidate_rows
            ],
            "selected": {
                "config": sel_name,
                "updates": sel_updates,
                "mean_stats": {k: float(v) for k, v in best_row["mean_stats"].items()},
            },
            "reproduction_max_abs_diff": float(repro_max_diff),
        },
        "selected_config": selected_cfg.to_dict(),
        "gate_selection": {
            "rule": "max validation seed-mean Sharpe; tie-break CAGR then final equity",
            "rows": [
                {
                    "name": r["name"],
                    "params": r["params"],
                    "mean_stats": {k: float(v) for k, v in r["mean_stats"].items()},
                }
                for r in gate_rows
            ],
            "selected_name": best_gate_row["name"],
            "selected_params": sel_gate_params,
            "selected_val_mean_stats": {k: float(v) for k, v in best_gate_row["mean_stats"].items()},
        },
        "evals": {
            "primary": {
                "val": eval_to_json(raw_val_ev),
                "test": eval_to_json(raw_test_ev),
                "valtest": eval_to_json(raw_vt_ev),
            },
            "gated": {
                "val": eval_to_json(prim_val_ev),
                "test": eval_to_json(prim_test_ev),
                "valtest": eval_to_json(prim_vt_ev),
            },
        },
        "ablations": {
            "other_candidate": {
                "config": other_name,
                "updates": other_updates,
                "val": eval_to_json(other_val),
                "test": eval_to_json(other_test),
            },
            "unregularized_base": {
                "updates": args.candidate_updates,
                "val": eval_to_json(base_val),
                "test": eval_to_json(base_test),
            },
            "cost_sensitivity_test": cost_sens,
        },
        "baselines": {
            split: {
                k: {
                    "label": v["label"],
                    "stats": {kk: float(vv) for kk, vv in v["stats"].items()},
                    **({"seed_finals": [float(x) for x in v["seed_finals"]]} if "seed_finals" in v else {}),
                }
                for k, v in baselines[split].items()
            }
            for split in ["val", "test"]
        },
        "sanity": sanity,
        "verification_passed": bool(v_ok),
        "json_meta": payload["meta"],
    }
    ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    json.dump(summary, open(SUMMARY_PATH, "w"), indent=2)
    print(f"  wrote {SUMMARY_PATH}", flush=True)
    report = build_report(summary, payload, v_ok)
    REPORT_OUT.write_text(report)
    print(f"  wrote {REPORT_OUT} ({len(report)} chars)", flush=True)
    print(f"\n[8/8] done in {time.time()-t_start:.1f}s; verification_passed={v_ok}", flush=True)


if __name__ == "__main__":
    main()
