"""Baselines and performance metrics for the PPO v0 challenger.

Benchmarks match the main replay conventions (see build_replay_dashboard.py):
  static 60/30/10, equal weight, 1wk momentum, BTC, ETH (weekly rebalanced,
  no transaction costs, as in the main replay), plus CPM 8-seed mean from
  datasets/seed_runs/seed_{0..7}.npz, and two causal rule baselines with 10 bps
  transaction costs: vol-targeted static and a simple trend/momentum rule.
"""

from __future__ import annotations

import argparse
from typing import Dict, List, Optional, Tuple

import numpy as np

from data import DATASETS_DIR, INIT_WEIGHTS, ReplayData, load_replay_data
from env import (
    DEFAULT_CAPS,
    DEFAULT_COST_BPS,
    apply_risk_gate_weights,
    gate_value,
    softmax_capped,
)

W_STATIC = np.array([0.6, 0.3, 0.1], dtype=np.float64)
W_EQUAL = np.array([1 / 3, 1 / 3, 1 / 3], dtype=np.float64)


def compute_stats(
    eq: np.ndarray,
    wr: np.ndarray,
    w: Optional[np.ndarray] = None,
    cost: Optional[np.ndarray] = None,
    init_w: np.ndarray = INIT_WEIGHTS,
    ddof: int = 1,
) -> Dict[str, float]:
    """Compute weekly performance stats from frame arrays.

    eq/wr/w are length F (frames), wr[0]=0; realized weekly returns are wr[1:].
    w is the action chosen at each frame (F rows); transition into frame k
    (k=1..F-1) is driven by w[k-1] relative to prev action/init_w.
    cost[k] is the cost of transition into frame k (cost[0]=0).
    """
    eq = np.asarray(eq, dtype=np.float64)
    wr = np.asarray(wr, dtype=np.float64)
    r = wr[1:]
    n_trans = len(r)
    final_eq = float(eq[-1])
    growth = final_eq / 1000.0
    cagr = float(growth ** (52.0 / n_trans) - 1.0) if n_trans > 0 and growth > 0 else float("nan")
    if n_trans > 1:
        sd = float(np.std(r, ddof=ddof))
        mean_r = float(np.mean(r))
        vol = sd * np.sqrt(52.0)
        sharpe = mean_r / sd * np.sqrt(52.0) if sd > 1e-12 else float("nan")
    else:
        mean_r, vol, sharpe = float("nan"), float("nan"), float("nan")
    downside = float(np.sqrt(np.mean(np.minimum(r, 0.0) ** 2))) if n_trans > 0 else float("nan")
    sortino = float(np.mean(r) / downside * np.sqrt(52.0)) if downside > 1e-12 else float("nan")
    if len(eq) > 0:
        peak = np.maximum.accumulate(eq)
        mdd = float(np.min(eq / peak - 1.0))
    else:
        mdd = float("nan")
    out = {
        "final_equity": final_eq,
        "total_return": final_eq / 1000.0 - 1.0,
        "cagr": cagr,
        "vol": vol,
        "sharpe": sharpe,
        "sortino": sortino,
        "max_dd": mdd,
        "mean_weekly": mean_r,
        "weeks": n_trans,
    }
    if cost is not None:
        c = np.asarray(cost, dtype=np.float64)[1:]
        out["cost_drag_bps_ann"] = float(np.mean(c) * 52.0 * 1e4) if len(c) else 0.0
        out["total_cost_pct"] = float(np.sum(c) * 100.0 / max(1.0, np.mean(eq[:-1]) / 1000.0))
    if w is not None:
        w = np.asarray(w, dtype=np.float64)
        n_actions = max(len(w) - 1, 0) if len(w) > 1 else len(w)
        if n_actions > 0:
            diffs = np.empty((n_actions, 3), dtype=np.float64)
            diffs[0] = w[0] - init_w
            for k in range(1, n_actions):
                diffs[k] = w[k] - w[k - 1]
            turn = 0.5 * np.abs(diffs).sum(axis=1)
            out["turnover_1way_wk"] = float(turn.mean())
            out["turnover_1way_ann"] = float(turn.mean() * 52.0)
        else:
            out["turnover_1way_wk"] = 0.0
            out["turnover_1way_ann"] = 0.0
        out["mean_w_btc"] = float(w[:, 0].mean())
        out["mean_w_eth"] = float(w[:, 1].mean())
        out["mean_w_usd"] = float(w[:, 2].mean())
        out["usd_gt_half"] = float((w[:, 2] > 0.5).mean()) if len(w) else 0.0
    return out


def summarize_seeds(stats_list: List[Dict[str, float]], keys: List[str]) -> Dict[str, Dict[str, float]]:
    out: Dict[str, Dict[str, float]] = {}
    for k in keys:
        vals = np.array([s[k] for s in stats_list if np.isfinite(s[k])], dtype=np.float64)
        if len(vals) == 0:
            out[k] = {"mean": float("nan"), "std": float("nan"), "min": float("nan"), "median": float("nan"), "max": float("nan")}
            continue
        out[k] = {
            "mean": float(vals.mean()),
            "std": float(vals.std(ddof=0)),
            "min": float(vals.min()),
            "median": float(np.median(vals)),
            "max": float(vals.max()),
        }
    return out


# ---- Rule / baseline weight generators (causal at each frame e) ----

def static_weights(data: ReplayData, e: int, mix: np.ndarray = W_STATIC) -> np.ndarray:
    return np.asarray(mix, dtype=np.float64)


def momentum1_weights(data: ReplayData, e: int) -> np.ndarray:
    """1-week momentum as in main replay: hold winner of completed week e-1.

    For decision at frame e in our convention (earns W[e+1]), main replay's
    mom at frame e+1 picks the winner of W[e].  So at frame e we compare W[e,0]
    vs W[e,1] (completed week known at frame e).  At frame 0 main replay uses
    BTC (its mom[0]=0); our rollout starts at frame s>=0 and applies W[e].
    """
    pick = 0 if data.W[e, 0] >= data.W[e, 1] else 1
    w = np.zeros(3)
    w[pick] = 1.0
    return w


def vol_target_static_weights(data: ReplayData, e: int, target_vol: float = 0.45, lookback: int = 13) -> np.ndarray:
    """Scale the 60/30 crypto sleeve by target_vol / trailing realized vol.

    Trailing vol is annualized weekly std of the 60/30 crypto sleeve return
    over the last `lookback` weeks ending at frame e (inclusive); no leverage,
    scale in [0,1], USD keeps the remainder (minimum 0.1 USD when scale=1).
    """
    if e < lookback - 1:
        return W_STATIC.copy()
    c0 = data.W[e - lookback + 1 : e + 1, 0]
    c1 = data.W[e - lookback + 1 : e + 1, 1]
    sleeve = (0.6 * c0 + 0.3 * c1) / 0.9
    vol = float(np.std(sleeve, ddof=1) * np.sqrt(52.0))
    scale = float(np.clip(target_vol / max(vol, 1e-6), 0.0, 1.0))
    return np.array([0.6 * scale, 0.3 * scale, 1.0 - 0.9 * scale], dtype=np.float64)


def trend_rule_weights(data: ReplayData, e: int) -> np.ndarray:
    """Simple causal price-only trend/momentum rule baseline.

    score_a = 0.5*mom4 + 0.5*mom26 for BTC/ETH (both known at frame e).
    If max score > 0: 60% higher-score asset, 30% other crypto, 10% USD.
    Else: 10% BTC, 10% ETH, 80% USD.
    """
    if e < 25:
        return W_STATIC.copy()
    idx = lambda name: data.feature_index(name)
    rf = data.raw_features[e]
    s_btc = 0.5 * rf[idx("mom4_BTC")] + 0.5 * rf[idx("mom26_BTC")]
    s_eth = 0.5 * rf[idx("mom4_ETH")] + 0.5 * rf[idx("mom26_ETH")]
    if max(s_btc, s_eth) > 0.0:
        if s_btc >= s_eth:
            return np.array([0.6, 0.3, 0.1], dtype=np.float64)
        return np.array([0.3, 0.6, 0.1], dtype=np.float64)
    return np.array([0.1, 0.1, 0.8], dtype=np.float64)


def rollout_weights(
    data: ReplayData,
    weight_fn,
    start_idx: int,
    end_idx: int,
    cost_bps: float = 0.0,
    gate_params: Optional[Dict] = None,
    init_w: np.ndarray = INIT_WEIGHTS,
) -> Dict[str, np.ndarray]:
    """Generic causal rollout for a weight rule (no policy network)."""
    n_frames = end_idx - start_idx + 1
    eq = np.empty(n_frames)
    wr = np.zeros(n_frames)
    gross = np.zeros(n_frames)
    cost = np.zeros(n_frames)
    w_arr = np.empty((n_frames, 3))
    gate_arr = np.ones(n_frames)
    prev_w = np.asarray(init_w, dtype=np.float64).copy()
    cur_eq = 1000.0
    for k in range(n_frames):
        e = start_idx + k
        w = np.asarray(weight_fn(data, e), dtype=np.float64)
        if gate_params is not None:
            g = gate_value(data, e, gate_params)
            gate_arr[k] = g
            w = apply_risk_gate_weights(w, g)
        # ensure valid simplex
        w = np.clip(w, 0.0, None)
        w = w / w.sum()
        w_arr[k] = w
        if k < n_frames - 1:
            c = (cost_bps / 1e4) * np.abs(w - prev_w).sum()
            gr = float(np.dot(w, data.W[e + 1]))
            net = gr - c
            cur_eq *= 1.0 + net
            eq[k + 1] = cur_eq
            wr[k + 1] = net
            gross[k + 1] = gr
            cost[k + 1] = c
        else:
            eq[k] = cur_eq
        prev_w = w
    eq[0] = 1000.0
    return {
        "eq": eq,
        "wr": wr,
        "w": w_arr,
        "gross": gross,
        "cost": cost,
        "gate": gate_arr,
        "dates": [data.date_strs[i] for i in range(start_idx, end_idx + 1)],
    }


def load_cpm_seed_curves(data: ReplayData) -> Dict[int, np.ndarray]:
    """CPM 8-seed equity curves (per-seed, rebased $1000 at frame 0)."""
    curves = {}
    for sid in range(8):
        d = np.load(DATASETS_DIR / "seed_runs" / f"seed_{sid}.npz")
        v = d["V"].sum(axis=1).astype(np.float64)
        if len(v) != data.n:
            raise ValueError(f"seed {sid} length mismatch")
        curves[sid] = v / v[0] * 1000.0
    return curves


def cpm_window_curves(cpm_curves: Dict[int, np.ndarray], start_idx: int, end_idx: int) -> Dict[int, Dict[str, np.ndarray]]:
    """Rebase each CPM seed curve at start_idx and return frame arrays + weights."""
    out = {}
    for sid, curve in cpm_curves.items():
        seg = curve[start_idx : end_idx + 1]
        eq = seg / seg[0] * 1000.0
        wr = np.zeros(len(eq))
        wr[1:] = eq[1:] / eq[:-1] - 1.0
        # weights from seed run R (chosen at each frame)
        d = np.load(DATASETS_DIR / "seed_runs" / f"seed_{sid}.npz")
        w = d["R"][start_idx : end_idx + 1].astype(np.float64)
        out[sid] = {"eq": eq, "wr": wr, "w": w}
    return out


def cpm_seed_mean(cpm_curves: Dict[int, np.ndarray], start_idx: int, end_idx: int) -> Tuple[np.ndarray, np.ndarray]:
    """Mean of per-seed rebased equity curves and frame-to-frame wr (CPM convention)."""
    per_seed = []
    for sid, curve in cpm_curves.items():
        seg = curve[start_idx : end_idx + 1]
        per_seed.append(seg / seg[0] * 1000.0)
    eq = np.mean(per_seed, axis=0)
    wr = np.zeros(len(eq))
    wr[1:] = eq[1:] / eq[:-1] - 1.0
    return eq, wr


def baseline_pack(data: ReplayData) -> Dict[str, Dict[str, np.ndarray]]:
    """Full-period baseline curves for sanity check against known replay finals."""
    out = {}
    for name, fn in [
        ("static", lambda d, e: static_weights(d, e, W_STATIC)),
        ("equal", lambda d, e: static_weights(d, e, W_EQUAL)),
        ("btc", lambda d, e: np.array([1.0, 0.0, 0.0])),
        ("eth", lambda d, e: np.array([0.0, 1.0, 0.0])),
        ("mom", momentum1_weights),
        ("vol_target", lambda d, e: vol_target_static_weights(d, e, 0.45, 13)),
        ("trend_rule", trend_rule_weights),
    ]:
        out[name] = rollout_weights(data, fn, 0, data.n - 1, cost_bps=0.0)
    cpm_curves = load_cpm_seed_curves(data)
    eq, wr = cpm_seed_mean(cpm_curves, 0, data.n - 1)
    out["cpm_mean"] = {"eq": eq, "wr": wr}
    return out


def sanity_check() -> bool:
    data = load_replay_data()
    pack = baseline_pack(data)
    known = {
        "static": 146393.72,
        "equal": 70593.01,
        "btc": 100218.29,
        "eth": 125497.89,
        "mom": 439412.22,
        "cpm_mean": 101697.8,
    }
    ok = True
    print("Baseline full-period sanity check (552 frames, $1,000 start):")
    for k, expected in known.items():
        got = float(pack[k]["eq"][-1])
        diff = got - expected
        good = abs(diff) < 1.0
        ok = ok and good
        print(f"  {k:10s} got {got:12.2f}  expected {expected:12.2f}  diff {diff:+.2f}  {'OK' if good else 'MISMATCH'}")
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sanity", action="store_true", help="verify baselines against known replay finals")
    args = ap.parse_args()
    if args.sanity:
        if not sanity_check():
            raise SystemExit(1)
    else:
        sanity_check()
