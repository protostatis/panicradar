import argparse
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np
import pandas as pd

for _n, _v in [("int", int), ("float", float), ("bool", bool), ("object", object)]:
    if not hasattr(np, _n):
        setattr(np, _n, _v)

import pygad
import torch
from pygad import torchga

torch.set_num_threads(1)
from portfolio_model import LSTMModel

BASE = str(HERE / "datasets") + os.sep
OUT = str(HERE / "datasets" / "seed_runs") + os.sep


def load_data():
    td = pd.read_parquet(BASE + "ticker_daily_extended.pqt")
    eth = td[td.ticker == "ETH-USD"].copy()
    btc = td[td.ticker == "BTC-USD"].copy().reindex(eth.index)
    assert btc["open"].notna().all()
    ret = np.column_stack(
        [
            btc["close"].values / btc["open"].values,
            eth["close"].values / eth["open"].values,
            np.ones(len(eth)),
        ]
    )
    return td, eth.index, ret


def get_cp(ret, period, n):
    cp = np.zeros((n, 3))
    for e in range(n):
        sl = ret[e * period : (e + 1) * period]
        if len(sl) > 0:
            cp[e] = np.cumprod(sl, axis=0)[-1]
    return cp


def run(seed, td_index, ret, period=7, out_suffix="", verbose=False):
    N = len(ret) // period
    cp = get_cp(ret, period, N)

    def gen(e, total, ratio):
        # exact arithmetic of original: alloc = ratio * total; result = (cp-1)*alloc + alloc
        if e >= N:
            return np.zeros(3)
        alloc = ratio.reshape(3) * total
        return ((cp[e] - 1.0) * alloc + alloc).astype(float)

    sol_pred = {}
    sol_portfolio = {}
    prev_pred = np.array([[0.6], [0.3], [0.1]])
    prev_portfolio = np.array([600.0, 300.0, 100.0])
    epoch = [0]
    R = np.zeros((N, 3))
    V = np.zeros((N, 3))

    model = None
    torch_ga = None

    def fitness_func(solution, sol_idx):
        nonlocal model
        model_weights_dict = torchga.model_weights_as_dict(model=model, weights_vector=solution)
        model.load_state_dict(model_weights_dict)
        data_inputs = gen(epoch[0], float(prev_portfolio.sum()), prev_pred)
        sol_portfolio[sol_idx] = data_inputs
        pred = (
            torch.nn.functional.normalize(
                torch.abs(model(torch.from_numpy(data_inputs).float())), p=1, dim=0
            )
            .reshape(3, 1)
            .detach()
            .numpy()
        )
        sol_pred[sol_idx] = pred
        updated_pred = gen(epoch[0], float(prev_portfolio.sum()), pred)
        reg_fact1 = 1e-1
        reg_fact2 = 1e-3
        sf = (
            updated_pred.sum()
            - reg_fact1 * updated_pred.sum() * (np.abs(prev_pred - pred)).sum()
            - reg_fact2 / np.cumprod(pred, axis=0)[-1] * updated_pred.sum()
        )
        return float(sf[0])

    def callback_generation(ga_instance):
        nonlocal prev_pred, prev_portfolio
        e = epoch[0]
        sol_idx = ga_instance.best_solution()[2]
        prev_pred = sol_pred[sol_idx]
        prev_portfolio = sol_portfolio[sol_idx]
        R[e] = sol_pred[sol_idx].flatten()
        V[e] = sol_portfolio[sol_idx].flatten()
        epoch[0] += 1

    np.random.seed(seed)
    torch.manual_seed(seed)
    model = LSTMModel(3, 32, 4, 3, 0.2)
    torch_ga = torchga.TorchGA(model=model, num_solutions=120)
    ga = pygad.GA(
        num_generations=N,
        num_parents_mating=12,
        initial_population=torch_ga.population_weights,
        fitness_func=fitness_func,
        crossover_type="uniform",
        mutation_type=None,
        on_generation=callback_generation,
    )
    t0 = time.time()
    ga.run()
    dt = time.time() - t0
    return R, V, dt, N, cp


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=str, default="0")
    ap.add_argument("--tag", type=str, default="")
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    td, idx, ret = load_data()
    for s in [int(x) for x in args.seeds.split(",")]:
        R, V, dt, N, cp = run(s, idx, ret)
        np.savez(OUT + f"seed_{s}{args.tag}.npz", R=R, V=V, dt=dt, seed=s)
        print(
            f"seed {s}: done in {dt:.1f}s finalAI={V.sum(1)[-1]:.0f} ratiosum={R.sum(1).mean():.6f}",
            flush=True,
        )
