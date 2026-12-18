"""Export the frozen macro PPO 8-seed ensemble as a replay-dashboard challenger JSON.

Aligns to the main replay's frame convention:
- frame date = decision date (weekly Thursday); weights at that frame apply to the next week
- first OOS decision frame is 2021-12-30, first OOS return week ends 2022-01-06
- equity is rebased to $1,000 at the first challenger frame
- 8 individual seed paths use each model's deterministic mean action; ensemble = mean action of all 8

Output contract matches replay_template/build_replay_dashboard.py `--challenger-json`.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ppo_lib as L

torch.set_num_threads(1)
RUN_DIR = HERE / "runs"
DEFAULT_OUT = HERE.parent / "out" / "ppo_macro_replay_data.json"


def build_model(obs_dim, state):
    ac = L.ActorCritic(obs_dim, 64)
    if isinstance(state, np.ndarray):
        state = state.item()
    ac.load_state_dict({k: torch.tensor(v) for k, v in state.items()})
    ac.eval()
    return ac


def rollout(model, Xs, W, trans, prev_w_init=(0.6, 0.3, 0.1)):
    """Deterministic mean-action rollout over OOS transitions + next decision at final frame."""
    env = L.Env(Xs, W, L.FEE)
    prev_w = np.array(prev_w_init, dtype=float)
    rets, ws = [], []
    with torch.no_grad():
        for t in trans:
            obs = torch.from_numpy(env.observe(t, prev_w)).unsqueeze(0)
            w = model.mean_action(obs).squeeze(0).numpy()
            w = w / w.sum()
            net, cost, turn, post_w = env.step_reward(t, w, prev_w)
            rets.append(net)
            ws.append(w.copy())
            prev_w = post_w
        # The final replay frame has no realized next week; store the policy target there.
        t_last = len(W) - 1
        obs = torch.from_numpy(env.observe(t_last, prev_w)).unsqueeze(0)
        w_last = model.mean_action(obs).squeeze(0).numpy()
        w_last = w_last / w_last.sum()
    return np.array(rets), np.array(ws), w_last


def rollout_ensemble(models, Xs, W, trans, prev_w_init=(0.6, 0.3, 0.1)):
    env = L.Env(Xs, W, L.FEE)
    prev_w = np.array(prev_w_init, dtype=float)
    rets, ws = [], []
    with torch.no_grad():
        for t in trans:
            obs = torch.from_numpy(env.observe(t, prev_w)).unsqueeze(0)
            w = np.mean([m.mean_action(obs).squeeze(0).numpy() for m in models], axis=0)
            w = w / w.sum()
            net, cost, turn, post_w = env.step_reward(t, w, prev_w)
            rets.append(net)
            ws.append(w.copy())
            prev_w = post_w
        t_last = len(W) - 1
        obs = torch.from_numpy(env.observe(t_last, prev_w)).unsqueeze(0)
        w_last = np.mean([m.mean_action(obs).squeeze(0).numpy() for m in models], axis=0)
        w_last = w_last / w_last.sum()
    return np.array(rets), np.array(ws), w_last


def make_frames(rets, ws, w_last, decision_dates, final_date):
    """Build challenger frames given 259 transitions, their decision dates, and final date."""
    n = len(rets)
    assert len(ws) == n and len(decision_dates) == n
    eq = [1000.0]
    for r in rets:
        eq.append(eq[-1] * (1.0 + float(r)))
    frames = []
    for j in range(n):
        frames.append(
            {
                "d": decision_dates[j],
                "eq": round(eq[j], 2),
                "wr": 0.0 if j == 0 else round(float(rets[j - 1]), 6),
                "w": [round(float(x), 4) for x in ws[j]],
            }
        )
    frames.append(
        {
            "d": final_date,
            "eq": round(eq[-1], 2),
            "wr": round(float(rets[-1]), 6),
            "w": [round(float(x), 4) for x in w_last],
        }
    )
    return frames, eq


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="macro", choices=["macro", "price"])
    ap.add_argument("--iters", type=int, default=100)
    ap.add_argument("--seeds", default="0,1,2,3,4,5,6,7")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    seed_ids = [s.strip() for s in args.seeds.split(",") if s.strip()]
    W, fd, ret, dates = L.load_data()
    Xp, Xf, _, _ = L.build_features(W, fd)
    X = Xf if args.variant == "macro" else Xp
    trans = L.make_transitions(fd)
    tr, val, test = L.split_indices(fd, trans)
    trans_all = np.concatenate([val, test])

    runs = []
    for sid in seed_ids:
        path = RUN_DIR / f"{args.variant}_s{sid}_it{args.iters}.npz"
        d = dict(np.load(path, allow_pickle=True))
        state = d["state"]
        if isinstance(state, np.ndarray):
            state = state.item()
        runs.append((sid, d, state))

    # Use the scaler saved with the trained checkpoints (not a freshly recomputed one).
    saved_mu = np.asarray(runs[0][1]["mu"], dtype=float)
    saved_sd = np.asarray(runs[0][1]["sd"], dtype=float)
    mu, sd = L.scale_features(X, tr)
    if not (np.allclose(saved_mu, mu, atol=1e-6) and np.allclose(saved_sd, sd, atol=1e-6)):
        print("WARNING: saved scaler differs from recomputed train scaler; using saved scaler.")
    for sid, d, _ in runs[1:]:
        if not np.allclose(np.asarray(d["mu"], dtype=float), saved_mu, atol=1e-9):
            print(f"WARNING: seed {sid} mu differs from seed {seed_ids[0]} mu")
    Xs = (X - saved_mu) / saved_sd
    ac_runs = [(sid, d, build_model(Xs.shape[1] + 3, state)) for sid, d, state in runs]
    models = [ac for _, _, ac in ac_runs]
    ens_rets, ens_ws, ens_w_last = rollout_ensemble(models, Xs, W, trans_all)

    decision_dates = [fd[t].strftime("%Y-%m-%d") for t in trans_all]
    final_date = fd[trans_all[-1] + 1].strftime("%Y-%m-%d")
    frames, _ = make_frames(ens_rets, ens_ws, ens_w_last, decision_dates, final_date)

    seeds_blob = {}
    seed_finals = {}
    for sid, d, ac in ac_runs:
        rets, ws, w_last = rollout(ac, Xs, W, trans_all)
        seed_frames, seed_eq = make_frames(rets, ws, w_last, decision_dates, final_date)
        seeds_blob[sid] = {
            "eq": [f["eq"] for f in seed_frames],
            "w": [f["w"] for f in seed_frames],
        }
        seed_finals[sid] = round(seed_eq[-1], 2)

    label = "Macro Allocator (Frozen)" if args.variant == "macro" else "Price-Only Allocator"
    desc = (
        f"{label} — {('macro-conditioned (VIX, DXY, 10Y, S&P)' if args.variant == 'macro' else 'price-only')} "
        f"weekly BTC/ETH/USD allocation policy; {len(seed_ids)}-seed ensemble; "
        "causal OOS 2022-2026; net 10 bps per L1 turnover; research preview, not validated"
    )
    payload = {
        "meta": {
            "key": "ppo",
            "label": label,
            "color": "#f472b6",
            "desc": desc,
            "model": f"ppo_{args.variant}_v0",
            "feature_set": "price+macro" if args.variant == "macro" else "price-only",
            "cost_bps": 10,
            "range": [frames[0]["d"], frames[-1]["d"]],
            "weeks": len(frames),
            "seed_ids": seed_ids,
            "latest_weights": frames[-1]["w"],
            "note": (
                "Causal OOS decision frame starts 2021-12-30; first OOS return week ends 2022-01-06. "
                "Frozen model trained on outcomes <= 2021-12-31; no retraining on OOS. "
                "Equity rebased to $1,000 at first frame. Research only; see RESEARCH_PROTOCOL.md."
            ),
            "split": {
                "train": ["2016-05-26", "2021-12-31"],
                "val": ["2022-01-01", "2023-12-31"],
                "test": ["2024-01-01", "2026-12-17"],
            },
            "seed_finals": seed_finals,
            "seed_final_min": min(seed_finals.values()),
            "seed_final_max": max(seed_finals.values()),
            "seed_final_mean": round(float(np.mean(list(seed_finals.values()))), 2),
            "source": "scripts/cpm_replay/ppo_macro frozen runs (it100), macro_daily.pqt",
        },
        "frames": frames,
        "seeds": seeds_blob,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(payload, f, separators=(",", ":"))
    print(f"wrote {args.out} ({args.out.stat().st_size} bytes)")
    print(f"frames {len(frames)} ({frames[0]['d']} -> {frames[-1]['d']}) seeds {len(seeds_blob)}")
    print(
        "ensemble final $",
        round(frames[-1]["eq"], 2),
        "seed finals",
        seed_finals,
    )
    print("mean weights", np.round(np.mean([f["w"] for f in frames[:-1]], axis=0), 3))


if __name__ == "__main__":
    main()
