"""Early walk-forward macro PPO: 2016-2018 training warmup, OOS from 2019 onward.

Extends the yearly walk-forward to include the 2019-2021 up-market instead of
starting only in 2022. Each year Y trains on transitions whose outcome date is
at least `embargo_weeks` before the first evaluation outcome of Y, then evaluates
the fold causally on year Y. Saves runs/wf_early_{variant}_s{seed}.pt.
"""

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ppo_lib as L

torch.set_num_threads(1)
RUN_DIR = HERE / "runs"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="macro", choices=["macro", "price"])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--iters", type=int, default=100)
    ap.add_argument("--years", default="2019,2020,2021,2022,2023,2024,2025,2026")
    ap.add_argument("--embargo-weeks", type=int, default=4)
    args = ap.parse_args()
    years = [int(y) for y in args.years.split(",") if y.strip()]

    W, fd, ret, dates = L.load_data()
    Xp, Xf, _, _ = L.build_features(W, fd)
    X = Xf if args.variant == "macro" else Xp
    trans = L.make_transitions(fd)

    all_rets, all_w, all_turns = [], [], []
    fold_models = []
    prev_w = np.array([0.6, 0.3, 0.1])
    t0 = time.time()

    for Y in years:
        cutoff = pd.Timestamp(f"{Y-1}-12-31") - pd.Timedelta(weeks=args.embargo_weeks)
        tr = trans[fd[trans + 1] <= cutoff]
        ev = trans[pd.DatetimeIndex(fd[trans + 1]).year == Y]
        if len(ev) == 0:
            continue
        mu, sd = L.scale_features(X, tr)
        Xs = (X - mu) / sd
        ac = L.train_ppo(Xs, W, tr, seed=args.seed + Y * 101, iters=args.iters, verbose=False)
        env = L.Env(Xs, W, L.FEE)
        ac.eval()
        fold_rets = []
        fold_w = []
        with torch.no_grad():
            for t in ev:
                obs = torch.from_numpy(env.observe(t, prev_w)).unsqueeze(0)
                w = ac.mean_action(obs).squeeze(0).numpy()
                w = w / w.sum()
                net, cost, turn, post_w = env.step_reward(t, w, prev_w)
                fold_rets.append(net)
                fold_w.append(w.copy())
                all_rets.append(net)
                all_w.append(w.copy())
                all_turns.append(turn)
                prev_w = post_w
        fold_models.append(
            {
                "year": Y,
                "state": {k: v.numpy() for k, v in ac.state_dict().items()},
                "mu": mu,
                "sd": sd,
            }
        )
        rr = np.array(fold_rets)
        ww = np.array(fold_w)
        print(
            f"  {args.variant} s{args.seed} {Y}: n={len(ev)} ret={np.prod(1+rr)-1:.3f} "
            f"stat={L.perf_stats(rr)} meanw={np.round(ww.mean(0),2)} train_n={len(tr)}",
            flush=True,
        )

    all_rets = np.array(all_rets)
    all_w = np.array(all_w)
    dt = time.time() - t0
    print(
        f"WF-EARLY {args.variant} s{args.seed}: dt {dt:.1f}s OOS {L.perf_stats(all_rets)} "
        f"turn {np.mean(all_turns):.3f} meanw {np.round(all_w.mean(0),3)}",
        flush=True,
    )
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    out = RUN_DIR / f"wf_early_{args.variant}_s{args.seed}.pt"
    torch.save(
        {
            "rets": all_rets,
            "weights": all_w,
            "turns": np.array(all_turns),
            "dates": [fd[t + 1] for t in trans if pd.DatetimeIndex([fd[t + 1]]).year[0] in years],
            "models": fold_models,
            "variant": args.variant,
            "seed": args.seed,
            "iters": args.iters,
            "years": years,
            "embargo_weeks": args.embargo_weeks,
        },
        out,
    )
    print("saved", out, flush=True)


if __name__ == "__main__":
    main()
