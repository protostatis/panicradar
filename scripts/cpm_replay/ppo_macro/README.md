# PPO macro spike — research challenger

This folder preserves the macro-conditioned PPO spike reviewed in
[`../PPO_FINDINGS_REVIEW.md`](../PPO_FINDINGS_REVIEW.md). It is **research
only** — not validated performance, not the PanicRadar rules model, and not the
CPM GA/LSTM replay.

## What is here

- `ppo_lib.py` — causal weekly BTC/ETH/USD environment + features
  (price/vol/momentum/drawdown + macro: VIX, DXY, 10Y, S&P 500), Dirichlet
  actor-critic, GAE(γ, λ), clipped PPO surrogate, tanh MLP, drift-aware 10 bps
  per L1 turnover cost, baselines (`static`, `equal`, `momentum`, `vol-target`).
- `ppo_frozen.py` — frozen split: train outcomes ≤ 2021-12-31, evaluate
  OOS 2022-01-06 → 2026-12-17 (259 transitions); saves per-seed `.npz` with
  state/features scaler/rets/weights.
- `ppo_walkforward.py` — yearly walk-forward retraining (2022 → 2026), 5 seeds.
- `ppo_lagtest.py` — conservative 1-day macro lag robustness test.
- `analyze_ppo.py` — aggregates seeds/ensembles, baselines, yearly returns.
- `fetch_macro.py` — downloads `^VIX`, `DX-Y.NYB`, `^TNX`, `^GSPC` via yfinance
  into `../datasets/macro_daily.pqt` (reconstructed current history, **not**
  point-in-time vintage data; PIT audit still required).
- `export_challenger.py` — exports the frozen macro 8-seed ensemble to the
  replay dashboard challenger JSON contract; default output
  `../out/ppo_macro_replay_data.json`.
- `ppo_walkforward_early.py` — yearly walk-forward with 2016–2018 warmup,
  OOS 2019–2026, 4-week embargo, 8 seeds; saves
  `runs/wf_early_macro_s{0..7}.pt` (includes 2019–2021 up-market).
- `export_wf_early_challenger.py` — exports the early walk-forward 8-seed
  ensemble to `../out/ppo_macro_wf_early_replay_data.json` (full 552 frames,
  2016-05-26 → 2026-12-17): prepends a declared static 60/30/10 warmup through
  2018-12-20 so PPO overlaps static until 2018-12-27, then compounds active
  PPO from 2019 onward (full-period ensemble final $157,122).
- `runs/` — ignored, **not committed** research artifacts. Regenerate the
  seed runs/logs (frozen price/macro npz, walk-forward pt, macro-lag1 and
  early walk-forward `wf_early_macro_s{0..7}.pt`) with the training scripts
  below; only derived replay JSON and reports are committed. `datasets/macro_daily.pqt`
  and the other raw/derived datasets are likewise ignored local inputs.

## Key results (net, 10 bps per L1 turnover, OOS 2022-01-06 → 2026-12-17)

| Strategy | Final ($1k) | Sharpe | MaxDD | Turnover/wk |
|---|---:|---:|---:|---:|
| Static 60/30/10 | $853 | 0.18 | −59.9% | 0.020 |
| Equal weight | $916 | 0.14 | −48.5% | 0.029 |
| CPM 8-seed mean | $966 | 0.16 | −47.6% | 0.023 |
| Vol-target 40% 2:1 | $764 | 0.11 | −64.4% | 0.082 |
| 100% BTC | $989 | 0.25 | −63.5% | 0.000 |
| PPO frozen price-only (8 seeds) | $994 | 0.19 | −49.8% | 0.055 |
| **PPO frozen macro (8 seeds)** | **$1,168** | **0.27** | **−48.0%** | **0.090** |
| PPO walk-forward price-only (5 seeds) | $936 | 0.16 | −50.8% | 0.035 |
| PPO walk-forward macro (5 seeds) | $1,157 | 0.26 | −48.5% | 0.106 |

Locked test-only (2024–2026) cut and gate status are in
`../PPO_FINDINGS_REVIEW.md`: PPO macro $1,112 / Sharpe 0.28 vs CPM $1,009 /
0.18, matched-crypto static $1,020 / 0.19. Split advantages vs CPM are similar
in validation (+$93) and locked test (+$103), but the statistical gates are not
met and edge is not statistically established. Seed dispersion is large
($882–$1,476 frozen macro).

Early walk-forward (2019–2026, 8 seeds, 4-week embargo, 2016–2018 warmup)
ensemble final: **$14,663** (CAGR 39.9%, Sharpe 0.95, MaxDD −55.2%); seed
finals $9,229–$20,489; vs static $13,662, CPM $9,712, equal $9,452, BTC $12,964,
4w/26w trend rule $12,918, momentum $17,692 (Sharpe 0.87, MaxDD −79.4%).
See `PPO_FINDINGS_REVIEW.md` for caveats (new research variant, not the
pre-registered frozen spec; gates not yet run).

## Reproduce

`runs/` and `datasets/` are gitignored; train/fetch the inputs locally first
(commands below) before exporting or rebuilding the replay.

```bash
cd scripts/cpm_replay/ppo_macro

# analysis from saved runs (fast)
uv run --quiet --python 3.11 \
  --with "pandas<3" --with "numpy<2" --with "pyarrow<18" --with "torch" \
  python analyze_ppo.py

# export dashboard challenger JSON from existing frozen / early WF runs
uv run --quiet --python 3.11 \
  --with "pandas<3" --with "numpy<2" --with "pyarrow<18" --with "torch" \
  python export_challenger.py
uv run --quiet --python 3.11 \
  --with "pandas<3" --with "numpy<2" --with "pyarrow<18" --with "torch" \
  python export_wf_early_challenger.py

# rerun early walk-forward 2019-2026, 8 seeds (each ~70-80 s; run in parallel)
for s in 0 1 2 3 4 5 6 7; do
  uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" --with "torch" \
    python ppo_walkforward_early.py --seed "$s" --iters 100 &
done; wait

# rerun frozen seeds 0..7 (macro + price; ~12 s/seed, 8 parallel)
bash run_frozen_parallel.sh

# rerun yearly walk-forward, 5 seeds (macro + price)
bash run_wf_parallel.sh

# optional macro refresh (yfinance; overwrites datasets/macro_daily.pqt)
uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" --with yfinance \
  python fetch_macro.py
```

Then build the replay dashboard with the early walk-forward challenger used
for the public replay (or pass `out/ppo_macro_replay_data.json` for the frozen
macro challenger):

```bash
cd scripts/cpm_replay
uv run --quiet --python 3.11 \
  --with "pandas<3" --with "numpy<2" --with "pyarrow<18" \
  python build_replay_dashboard.py \
  --challenger-json out/ppo_macro_wf_early_replay_data.json
```

Note: `export_challenger.py` writes `out/ppo_macro_replay_data.json`; the
dashboard builder's default challenger path is `out/ppo_replay_data.json`.
Use the explicit flag above or copy/rename the chosen challenger JSON after the
protocol/final selection.

## Caveats

- Macro data from yfinance is reconstructed current history, not archived
  point-in-time vintages; a PIT audit is needed before confirmatory H3 claims.
  `build_features` uses same-date `ffill` on the frame date by default (frame
  date labels the last daily candle in the 7-day slice, which closes at the next
  00:00 UTC, after same-date US macro closes); the 1-day-lag run is the
  conservative check.
- Hyperparameter (`iters=100`) was not frozen via validation-only selection;
  200-iteration exploratory seeds range widely ($1,041–$2,152) with ~2× turnover.
- Frozen macro model trained ≤2021; walk-forward macro retrains yearly (no
  4-week embargo yet — see protocol).
- Not investment advice; no capital deployment.
