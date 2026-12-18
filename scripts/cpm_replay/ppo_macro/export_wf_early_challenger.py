"""Export the early macro walk-forward PPO ensemble (2019-2026) as a replay challenger JSON.

Uses runs/wf_early_macro_s{0..7}.pt (yearly retrain, 4-week embargo, training
warmup 2016-2018) and the same replay frame convention as export_challenger.py:
- frame date = decision date; weights apply to next week
- first decision frame is the last Thursday of 2018 (first OOS return week ends 2019-01-03)
- equity rebased to $1,000 at first challenger frame
- ensemble = mean action of all saved yearly fold models across seeds
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ppo_lib as L

torch.set_num_threads(1)
RUN_DIR = HERE / "runs"
DEFAULT_OUT = HERE.parent / "out" / "ppo_macro_wf_early_replay_data.json"


def build_model(obs_dim, state):
    ac = L.ActorCritic(obs_dim, 64)
    if isinstance(state, np.ndarray):
        state = state.item()
    ac.load_state_dict({k: torch.tensor(v) for k, v in state.items()})
    ac.eval()
    return ac


def make_frames(rets, ws, w_last, decision_dates, final_date):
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


def stats(rets):
    r = np.asarray(rets)
    n = len(r)
    eq = 1000 * np.cumprod(1 + r)
    cagr = (eq[-1] / 1000) ** (52 / n) - 1
    sh = r.mean() / (r.std(ddof=1) + 1e-12) * np.sqrt(52)
    mdd = (eq / np.maximum.accumulate(eq) - 1).min()
    return dict(final=round(float(eq[-1]), 0), CAGR=round(float(cagr * 100), 1), Sharpe=round(float(sh), 2),
                vol=round(float(r.std(ddof=1) * np.sqrt(52) * 100), 1), MaxDD=round(float(mdd * 100), 1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="0,1,2,3,4,5,6,7")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    seed_ids = [s.strip() for s in args.seeds.split(",") if s.strip()]

    W, fd, ret, dates = L.load_data()
    Xp, Xf, _, _ = L.build_features(W, fd)
    X = Xf  # macro variant
    trans = L.make_transitions(fd)
    years = [2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026]
    year_of = pd.DatetimeIndex(fd[trans + 1]).year
    trans_sel = trans[np.isin(year_of, years)]
    decision_dates = [fd[t].strftime("%Y-%m-%d") for t in trans_sel]
    final_date = fd[trans_sel[-1] + 1].strftime("%Y-%m-%d")
    t_last = len(W) - 1

    seed_data = {}
    seed_maps = {}
    for sid in seed_ids:
        path = RUN_DIR / f"wf_early_macro_s{sid}.pt"
        d = torch.load(path, map_location="cpu", weights_only=False)
        assert len(d["rets"]) == len(trans_sel), (sid, len(d["rets"]), len(trans_sel))
        seed_data[sid] = d
        ymap = {}
        for fold in d["models"]:
            Y = int(fold["year"])
            if Y not in years:
                continue
            mu = np.asarray(fold["mu"], dtype=float)
            sd = np.asarray(fold["sd"], dtype=float)
            Xs = (X - mu) / sd
            env = L.Env(Xs, W, L.FEE)
            ac = build_model(Xs.shape[1] + 3, fold["state"])
            ymap[Y] = (ac, env)
        seed_maps[sid] = ymap

    # Ensemble rollout: average mean-action weights across seeds each week.
    ens_rets, ens_ws = [], []
    prev_w = np.array([0.6, 0.3, 0.1])
    for Y in years:
        pairs = [seed_maps[sid][Y] for sid in seed_ids]
        ev = trans[year_of == Y]
        with torch.no_grad():
            for t in ev:
                ws = []
                for ac, env in pairs:
                    obs = torch.from_numpy(env.observe(t, prev_w)).unsqueeze(0)
                    w = ac.mean_action(obs).squeeze(0).numpy()
                    ws.append(w / w.sum())
                w = np.mean(ws, axis=0)
                w = w / w.sum()
                net, cost, turn, post_w = pairs[0][1].step_reward(t, w, prev_w)
                ens_rets.append(net)
                ens_ws.append(w.copy())
                prev_w = post_w
        print(f"  ensemble {Y}: n={len(ev)}", flush=True)
    with torch.no_grad():
        obs_ws = []
        for ac, env in [seed_maps[sid][years[-1]] for sid in seed_ids]:
            obs = torch.from_numpy(env.observe(t_last, prev_w)).unsqueeze(0)
            w = ac.mean_action(obs).squeeze(0).numpy()
            obs_ws.append(w / w.sum())
        ens_w_last = np.mean(obs_ws, axis=0)
        ens_w_last = ens_w_last / ens_w_last.sum()

    frames, _ = make_frames(ens_rets, ens_ws, ens_w_last, decision_dates, final_date)
    print("ensemble OOS 2019-2026", stats(ens_rets), "frames", len(frames), frames[0]["d"], "->", frames[-1]["d"])

    seeds_blob = {}
    seed_finals = {}
    for sid in seed_ids:
        d = seed_data[sid]
        prev_w_s = np.array([0.6, 0.3, 0.1])
        for idx, t in enumerate(trans_sel):
            w = np.asarray(d["weights"][idx], dtype=float)
            factors = 1.0 + W[t + 1]
            gross = float((w * factors).sum())
            prev_w_s = w * factors / gross
        ac, env = seed_maps[sid][years[-1]]
        with torch.no_grad():
            obs = torch.from_numpy(env.observe(t_last, prev_w_s)).unsqueeze(0)
            w_last = ac.mean_action(obs).squeeze(0).numpy()
            w_last = w_last / w_last.sum()
        sframes, seq = make_frames(np.asarray(d["rets"]), np.asarray(d["weights"]), w_last, decision_dates, final_date)
        seeds_blob[sid] = {"eq": [f["eq"] for f in sframes], "w": [f["w"] for f in sframes]}
        seed_finals[sid] = round(seq[-1], 2)
    print("seed finals", seed_finals)

    label = "Macro Allocator"
    payload = {
        "meta": {
            "key": "ppo",
            "label": label,
            "color": "#f472b6",
            "desc": (
                "Macro Allocator — macro-conditioned weekly BTC/ETH/USD allocation policy; yearly walk-forward, "
                "8-seed action-ensemble portfolio, declared Fixed Mix 60/30/10 warmup 2016-2018 then active from 2019, net 10 bps; research preview, not validated"
            ),
            "model": "ppo_macro_wf_early",
            "feature_set": "price+macro",
            "cost_bps": 10,
            "range": [frames[0]["d"], frames[-1]["d"]],
            "weeks": len(frames),
            "seed_ids": seed_ids,
            "latest_weights": frames[-1]["w"],
            "note": (
                "Yearly walk-forward retrain: initial 2019 fold uses outcomes through 2018-12-31 minus 4-week embargo "
                "(2016-2018 warmup); each later year retrains on all prior outcomes with 4-week embargo. "
                "Causal OOS track starts at first decision frame 2018-12-27 (first return week ends 2019-01-03). "
                "Equity rebased to $1,000 at first frame. Research only; see RESEARCH_PROTOCOL.md and PPO_FINDINGS_REVIEW.md."
            ),
            "split": {
                "warmup": ["2016-05-26", "2018-12-31"],
                "oos": [frames[0]["d"], frames[-1]["d"]],
            },
            "seed_finals": seed_finals,
            "seed_final_min": min(seed_finals.values()),
            "seed_final_max": max(seed_finals.values()),
            "seed_final_mean": round(float(np.mean(list(seed_finals.values()))), 2),
            "source": "scripts/cpm_replay/ppo_macro/runs/wf_early_macro_s*.pt (yearly WF, 4w embargo, it100)",
        },
        "frames": frames,
        "seeds": seeds_blob,
    }
    # Prepend a declared static 60/30/10 warmup from the replay start (2016-05-26)
    # through the frame before active PPO decisions begin (2018-12-27). This gives PPO
    # the same starting capital and full timeline as the benchmarks: static and PPO
    # lines overlap until 2018-12-27, then PPO takes over with active weights.
    import pandas as _pd

    data_dir = HERE.parent / "datasets"
    R = _pd.read_parquet(data_dir / "replay_today_ratio.pqt")
    td = _pd.read_parquet(data_dir / "ticker_daily_extended.pqt")
    eth = td[td.ticker == "ETH-USD"].copy()
    btc = td[td.ticker == "BTC-USD"].copy().reindex(eth.index)
    ret2 = np.column_stack([btc["close"] / btc["open"], eth["close"] / eth["open"], np.ones(len(eth))])
    W2 = np.array([np.cumprod(ret2[e * 7 : (e + 1) * 7], axis=0)[-1] - 1 for e in range(len(R))])
    static_wr = (W2 * np.array([0.6, 0.3, 0.1])).sum(1)
    eq_static = np.ones(len(R)) * 1000.0
    for e in range(1, len(R)):
        eq_static[e] = eq_static[e - 1] * (1.0 + static_wr[e])
    dates_all = [d.strftime("%Y-%m-%d") for d in R.index]
    start = dates_all.index(frames[0]["d"])
    assert len(frames) + start == len(R), (len(frames), start, len(R))

    pre = []
    for g in range(start):
        pre.append(
            {
                "d": dates_all[g],
                "eq": round(float(eq_static[g]), 2),
                "wr": 0.0 if g == 0 else round(float(eq_static[g] / eq_static[g - 1] - 1.0), 6),
                "w": [0.6, 0.3, 0.1],
            }
        )
    base0 = float(eq_static[start])
    full_frames = pre + [
        {
            "d": fr["d"],
            "eq": round(base0 * float(fr["eq"]) / 1000.0, 2),
            "wr": round(float(static_wr[start]), 6) if j == 0 else fr["wr"],
            "w": fr["w"],
        }
        for j, fr in enumerate(frames)
    ]
    assert len(full_frames) == len(R)
    assert full_frames[0]["d"] == dates_all[0] and full_frames[-1]["d"] == dates_all[-1]

    full_seeds = {}
    full_seed_finals = {}
    for sid in seed_ids:
        eqs = seeds_blob[sid]["eq"]
        ws = seeds_blob[sid]["w"]
        sframes = pre + [
            {
                "d": frames[j]["d"],
                "eq": round(base0 * float(eqs[j]) / 1000.0, 2),
                "wr": round(float(static_wr[start]), 6) if j == 0 else frames[j]["wr"],
                "w": ws[j],
            }
            for j in range(len(frames))
        ]
        full_seeds[sid] = {"eq": [f["eq"] for f in sframes], "w": [f["w"] for f in sframes]}
        full_seed_finals[sid] = round(sframes[-1]["eq"], 2)

    meta = payload["meta"]
    meta["desc"] = (
        "Macro Allocator — 2016–2018 Fixed Mix 60/30/10 warmup, active allocation "
        "from 2018-12-27 decision (first active week ends 2019-01-03); yearly walk-forward, "
        "8-seed action-ensemble portfolio, net 10 bps; research preview, not validated"
    )
    meta["range"] = [dates_all[0], dates_all[-1]]
    meta["weeks"] = len(full_frames)
    meta["latest_weights"] = full_frames[-1]["w"]
    meta["note"] = (
        "2016-05-26 through 2018-12-20 use a declared Fixed Mix 60/30/10 warmup policy, rebalanced weekly (Macro Allocator line "
        "overlaps static until 2018-12-27). Active allocation decisions start at the 2018-12-27 frame "
        "(first active return week ends 2019-01-03). Yearly walk-forward retraining with 4-week "
        "embargo: initial 2019 fold uses outcomes through 2018-12-31 minus embargo; each later "
        "year retrains on all prior outcomes. 8 seeds, net 10 bps, research only; not validated. "
        "Underlying method: macro-conditioned PPO policy (see ppo_macro/). Ensemble construction: "
        "each seed's mean target weights are averaged across seeds each week, then that single "
        "action-ensemble portfolio is compounded; the seed band shows individual seed equity paths, "
        "not the mean of seed equity curves."
    )
    meta["split"] = {
        "static_warmup": [dates_all[0], dates_all[start - 1]],
        "oos": [frames[0]["d"], frames[-1]["d"]],
    }
    meta["seed_finals"] = full_seed_finals
    meta["seed_final_min"] = min(full_seed_finals.values())
    meta["seed_final_max"] = max(full_seed_finals.values())
    meta["seed_final_mean"] = round(float(np.mean(list(full_seed_finals.values()))), 2)
    payload["frames"] = full_frames
    payload["seeds"] = full_seeds

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(payload, f, separators=(",", ":"))
    print("wrote", args.out, args.out.stat().st_size, "bytes; frames", len(full_frames), "seeds", len(full_seeds))
    print("ensemble final", full_frames[-1]["eq"], "seed finals", full_seed_finals)
    print("latest weights", full_frames[-1]["w"])


if __name__ == "__main__":
    main()
