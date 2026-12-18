# PPO v0 — price-only weekly allocation challenger (research)

**Bottom line (locked test, 2024-01-04 → 2026-12-17, 154 weekly transitions, net of 10 bps costs):** PPO v0 raw policy seed-mean final equity **$981** (CAGR -0.6%, Sharpe 0.17, Sortino 0.23, Max DD -50.2%). It beat 5/8 listed benchmarks (essentially matching equal weight, a ~0.1% edge within seed noise) and did **not** beat: BTC buy & hold (replay convention, no cost), trend/momentum rule (10 bps), CPM 8-seed mean (replay baseline, no explicit cost). The validation-tuned risk-gate variant `vol_0.45_0.90_0.05` improved validation but finished test at $830 (Sharpe -0.04, Max DD -51.1%), showing that validation gains did not transfer to the locked test.

Primary JSON `ppo` series = selected **raw PPO v0 policy** (no post-hoc risk gate); the risk gate is an ablation/variant tuned on validation only and reported separately.

This is a research backtest on committed CPM replay datasets, not live results and not investment advice. PPO v0 is price-only: it uses **no** macro, sentiment, or PanicRadar features. The 2016-2021 training split is in-sample; the delivered JSON contains only causal out-of-sample frames starting 2022-01-06.

## 1. Hypothesis and design

- **Hypothesis:** a small PPO policy trained causally on weekly BTC/ETH/USD allocations can learn price-only momentum/vol/drawdown timing and risk-managed allocation that competes with static/equal/momentum/CPM baselines out of sample.
- **Action:** long-only simplex over BTC/ETH/USD via Gaussian policy over 3 logits → softmax → capped simplex (caps BTC ≤ 0.75, ETH ≤ 0.55, USD ≤ 1.0; no leverage). Deterministic evaluation uses actor mean logits.
- **Reward:** `10 * log(1 + net_return) - optional drawdown penalty`, where `net_return = w · W[e+1] - (cost_bps/10000) * ||w - w_prev||_1`, cost_bps = 10 (10 bps per dollar traded; a 50% portfolio switch costs ~10 bps of NAV).
- **Environment:** weekly episodes of 52-156 frames inside the train split only (episode decisions e earn W[e+1]; last realized week ends at or before the last train frame 2021-12-30). Initial previous weights = 60/30/10.
- **Causal state features (39, price-only):** 1/4/13/26/52-week momentum; 4/13/52-week realized vol; vol term-structure ratio; 52-week drawdown and distance from 52-week mean; 28/91-day daily realized vol; 4-week average daily high-low range; 13-week negative-return fraction; BTC-ETH relative momentum, log ratio z-score/change, 13/52-week correlation, vol ratio, weekly return spread; plus current weights (3) → observation dim 42. Features at frame e use only slices ≤ e. Standardization is fit on train rows only and frozen for validation/test.
- **Policy/value network:** separate 2-hidden-layer tanh MLPs (hidden=32, 4,999 parameters total incl. log-std), orthogonal init, learnable diagonal Gaussian log-std on the 3 logits.
- **PPO:** 8 seeds (seeds 0..7), 16 parallel episodes, 64-step rollouts, GAE(γ=0.99, λ=0.95), clip 0.2, 4 epochs, minibatch 256, Adam lr=0.0002, weight_decay=0.001, entropy_coef=0.01, vf_coef=0.5, gradient clip 0.5, cosine LR over 240 updates; selected stopping update = 60 (cosine horizon 240). torch.set_num_threads(1).
- **Selected config (`reg`):** drawdown_penalty=0.0 (threshold 0.15), risk_aversion=0.0, updates=60, schedule_updates=240, caps=[0.75, 0.55, 1.0], cost_bps=10.0.
- **Risk gate variant (ablation; best of grid on validation only):** causal price-only gate `vol_0.45_0.90_0.05` = `{'mode': 'vol', 'vol_start': 0.45, 'vol_full': 0.9, 'g_min': 0.05}`. Scales the PPO crypto sleeve (BTC+ETH) by a multiplier g ∈ [g_min, 1] computed from trailing 13-week average annualized vol (and/or 26-week momentum + 52-week mean distance for trend modes); USD absorbs the remainder. Applied at decision time, so it remains long-only, no leverage, and causal. It is **not** included in the primary JSON series.

## 2. Exact commands

From repo root (`<repo-root>`):

```bash
# 0) Baseline sanity check against known replay finals
uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" \
  python scripts/cpm_replay/ppo/baselines.py --sanity

# 1) Full pipeline: train 8 seeds, select on val, lock test, write JSON + report
uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" --with torch \
  python scripts/cpm_replay/ppo/runner.py --seeds 8

# 2) Standalone train/eval utility example (one config, 8 seeds, saved checkpoints)
uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" --with torch \
  python scripts/cpm_replay/ppo/train_eval.py --config reg --updates 120 --schedule-updates 240 \
  --seeds 0,1,2,3,4,5,6,7 --out-dir scripts/cpm_replay/ppo/checkpoints --split val

# 3) Verify JSON contract, calendar alignment, weights, equity consistency
uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" \
  python scripts/cpm_replay/ppo/verify.py
```

Training/eval runtime for this run (8 seeds, 2 candidate configs + ablations): 226s. Checkpoints saved under `scripts/cpm_replay/ppo/checkpoints/` as `ppo_v0_seed{0..7}.pt`.

## 3. Split definitions and what is in-sample vs OOS

| Split | Frame dates (inclusive) | Frames | Weekly transitions | Role |
|---|---|---:|---:|---|
| train | 2016-05-26 → 2021-12-31 | 293 | 292 | In-sample: policy training episodes only (val/test never touched during training) |
| val | 2022-01-01 → 2023-12-31 | 104 | 103 | Out-of-sample wrt training; used for candidate/checkpoint selection and risk-gate variant tuning |
| test | 2024-01-01 → 2026-12-17 | 155 | 154 | Locked OOS: never used for training or selection; evaluated once after freezing |

- `frames` in `ppo_replay_data.json` cover **2022-01-06 → 2026-12-17** (259 frames, 258 transitions): the contiguous causal OOS period (val + test) starting at the first val frame, with `eq` rebased to $1,000 at 2022-01-06. At each frame e, `w[e]` is chosen from features through frame e and applies to the NEXT week W[e+1]; `wr[e]` is the return realized at frame e from w[e-1].
- **Not included as OOS:** the 293 train frames (2016-05-26 → 2021-12-30) and the 2016-2021 training decisions. No in-sample decisions are presented as out-of-sample. Full 552-frame causal walk-forward retraining was not attempted; the challenger is a frozen train-only policy evaluated causally on val+test, as permitted by the task.
- Validation (2022-2023) is OOS wrt training but was used to select the config/stopping update/risk gate. The locked test split (2024-01-04 → 2026-12-17) was untouched during selection. Reported test metrics are standalone rollouts starting 2024-01-04 with initial previous weights 60/30/10 and $1,000 rebased at that frame (154 weekly transitions; the JSON combined path starts 2022-01-06 with the same initial convention).

## 4. Validation-only selection (selection OOS, not untouched)

Selection rule (predeclared in `runner.py`): rank by validation seed-mean Sharpe, tie-break CAGR, then final equity. Candidate configs trained on train only; validation checkpoints every 20 updates; one global stopping update is selected across all seeds.

| Candidate | Updates | Val Final $ | Val CAGR | Val Sharpe | Val Sortino | Val MaxDD | Val turnover |
|---|---:|---:|---:|---:|---:|---:|---:|
| reg | 20 | $996 | -0.2% | 0.199 | 0.282 | -46.0% | 0.006 |
| reg | 40 | $995 | -0.3% | 0.198 | 0.281 | -46.0% | 0.010 |
| reg | 60 | $999 | -0.0% | 0.201 | 0.286 | -45.5% | 0.014 |
| reg | 80 | $995 | -0.3% | 0.199 | 0.284 | -46.1% | 0.018 |
| reg | 100 | $994 | -0.3% | 0.200 | 0.286 | -46.5% | 0.023 |
| reg | 120 | $996 | -0.2% | 0.200 | 0.286 | -46.2% | 0.028 |
| reg | 140 | $985 | -0.8% | 0.192 | 0.274 | -47.1% | 0.031 |
| reg | 160 | $987 | -0.6% | 0.196 | 0.281 | -47.3% | 0.032 |
| reg | 180 | $978 | -1.1% | 0.189 | 0.271 | -48.1% | 0.033 |
| reg | 200 | $978 | -1.1% | 0.189 | 0.270 | -48.1% | 0.035 |
| reg | 220 | $978 | -1.1% | 0.189 | 0.271 | -48.2% | 0.035 |
| reg | 240 | $974 | -1.3% | 0.187 | 0.267 | -48.7% | 0.035 |
| dd5 | 20 | $994 | -0.3% | 0.198 | 0.280 | -46.1% | 0.008 |
| dd5 | 40 | $989 | -0.5% | 0.188 | 0.266 | -45.6% | 0.013 |
| dd5 | 60 | $983 | -0.9% | 0.189 | 0.267 | -47.0% | 0.014 |
| dd5 | 80 | $983 | -0.8% | 0.188 | 0.266 | -46.8% | 0.017 |
| dd5 | 100 | $969 | -1.6% | 0.169 | 0.237 | -46.8% | 0.017 |
| dd5 | 120 | $968 | -1.6% | 0.166 | 0.233 | -46.7% | 0.019 |
| dd5 | 140 | $964 | -1.8% | 0.166 | 0.233 | -47.5% | 0.023 |
| dd5 | 160 | $952 | -2.5% | 0.155 | 0.217 | -48.4% | 0.028 |
| dd5 | 180 | $950 | -2.5% | 0.153 | 0.214 | -48.4% | 0.031 |
| dd5 | 200 | $949 | -2.6% | 0.156 | 0.217 | -48.9% | 0.033 |
| dd5 | 220 | $951 | -2.5% | 0.158 | 0.221 | -48.9% | 0.034 |
| dd5 | 240 | $947 | -2.7% | 0.152 | 0.212 | -48.7% | 0.035 |

**Selected:** `reg` at **60 updates** (val seed-mean Sharpe 0.201, CAGR -0.0%, final $999). Retraining the selected config/seeds at the chosen update with the same cosine horizon reproduced the validation snapshot (max abs eq diff 0.00e+00).

Risk gate grid (validation only, applied to the frozen selected policy; top 8 by val Sharpe):

| Gate | Mode / params | Val Final $ | Val CAGR | Val Sharpe | Val Sortino | Val MaxDD | Mean USD |
|---|---|---:|---:|---:|---:|---:|---:|
| vol_0.45_0.90_0.05 | mode=vol, vol_start=0.45, vol_full=0.9, g_min=0.05 | $1,088 | 4.4% | 0.291 | 0.435 | -36.7% | 51% |
| vol_0.45_0.90_0.10 | mode=vol, vol_start=0.45, vol_full=0.9, g_min=0.1 | $1,085 | 4.2% | 0.287 | 0.426 | -37.0% | 50% |
| volt_0.45_0.90_0.10 | mode=vol_trend, vol_start=0.45, vol_full=0.9, g_min=0.1, mom_thresh=0.0, ma_thresh=0.0 | $1,078 | 3.9% | 0.283 | 0.483 | -21.9% | 66% |
| vol_0.45_1.00_0.05 | mode=vol, vol_start=0.45, vol_full=1.0, g_min=0.05 | $1,078 | 3.9% | 0.278 | 0.407 | -37.9% | 48% |
| vol_0.45_0.90_0.20 | mode=vol, vol_start=0.45, vol_full=0.9, g_min=0.2 | $1,078 | 3.9% | 0.277 | 0.408 | -37.8% | 48% |
| vol_0.45_1.00_0.10 | mode=vol, vol_start=0.45, vol_full=1.0, g_min=0.1 | $1,075 | 3.7% | 0.274 | 0.400 | -38.2% | 48% |
| vol_0.45_0.90_0.30 | mode=vol, vol_start=0.45, vol_full=0.9, g_min=0.3 | $1,071 | 3.5% | 0.267 | 0.390 | -38.6% | 46% |
| vol_0.45_1.00_0.20 | mode=vol, vol_start=0.45, vol_full=1.0, g_min=0.2 | $1,069 | 3.4% | 0.266 | 0.386 | -38.9% | 46% |

**Selected gate variant (reported as ablation, not in primary JSON):** `vol_0.45_0.90_0.05` (vol fade start=0.45 full=0.90 g_min=0.05), validation seed-mean Sharpe 0.291 vs raw PPO 0.201. Gate parameters: `{'mode': 'vol', 'vol_start': 0.45, 'vol_full': 0.9, 'g_min': 0.05}`.

## 5. Out-of-sample metrics

### Locked test (2024-01-04 → 2026-12-17, 154 weekly transitions)

| Strategy | Final $ | Net CAGR | Vol | Sharpe | Sortino | Max DD | Turnover/wk (1-way) | Cost (bps/yr) | Mean USD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **PPO v0 raw (selected: reg@60)** | $981 | -0.6% | 36.7% | 0.17 | 0.23 | -50.2% | 0.011 | 14 | 30% |
| PPO v0 + risk gate `vol_0.45_0.90_0.05` (ablation) | $830 | -6.1% | 31.7% | -0.04 | -0.05 | -51.1% | 0.040 | 42 | 43% |
| static 60/30/10 (replay convention, no cost) | $948 | -1.8% | 44.6% | 0.19 | 0.26 | -59.8% | 0.000 | 0 | 10% |
| equal weight (replay convention, no cost) | $980 | -0.7% | 34.8% | 0.16 | 0.22 | -48.4% | 0.002 | 0 | 33% |
| 1wk momentum (replay convention, no cost) | $634 | -14.3% | 56.4% | 0.02 | 0.03 | -79.4% | 0.581 | 0 | 0% |
| vol-targeted static 45% / 13w (10 bps) | $821 | -6.5% | 42.3% | 0.06 | 0.08 | -61.9% | 0.025 | 26 | 17% |
| trend/momentum rule (10 bps) | $1,299 | 9.2% | 38.5% | 0.42 | 0.62 | -40.9% | 0.066 | 68 | 30% |
| CPM 8-seed mean (replay baseline, no explicit cost) | $1,008 | 0.3% | 33.8% | 0.18 | 0.25 | -47.5% | 0.021 | 0 | 34% |
| BTC buy & hold (replay convention, no cost) | $1,013 | 0.4% | 46.7% | 0.25 | 0.35 | -63.2% | 0.003 | 0 | 0% |
| ETH buy & hold (replay convention, no cost) | $631 | -14.4% | 63.3% | 0.08 | 0.11 | -68.7% | 0.005 | 0 | 0% |

Notes: PPO rows are net of 10 bps L1 rebalance costs; static/equal/BTC/ETH/1wk-momentum follow the main replay convention (weekly rebalanced, no explicit costs) for continuity with existing replay numbers; vol-target static and trend rule pay 10 bps; CPM 8-seed mean has no explicit transaction cost in the replay dataset. Turnover is one-way (`0.5*||Δw||_1`) per week. Cost is annualized cost drag in bps of NAV.

**Honest verdict:** on the locked test, raw PPO v0 seed-mean final $981 does not beat the CPM 8-seed mean ($1,008), beats static 60/30/10 ($948), marginally beats equal weight ($980; the margin is within seed noise), and does not beat the 10-bps trend rule ($1,299). Raw PPO v0 behaves like a diversified near-equal-weight portfolio with active tilt; it does not beat the CPM mean, BTC, or the trend rule on the locked test. The validation-tuned risk gate improved validation but degraded the locked test, an explicit out-of-sample warning about selecting hand-specified overlays on validation.

### Validation (2022-01-06 → 2023-12-28, 103 weekly transitions; selection OOS)

| Strategy | Final $ | Net CAGR | Vol | Sharpe | Sortino | Max DD | Turnover/wk (1-way) | Cost (bps/yr) | Mean USD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **PPO v0 raw (selected: reg@60)** | $999 | -0.0% | 39.7% | 0.20 | 0.29 | -45.5% | 0.014 | 16 | 32% |
| PPO v0 + risk gate `vol_0.45_0.90_0.05` (ablation) | $1,088 | 4.4% | 29.8% | 0.29 | 0.44 | -36.7% | 0.038 | 40 | 51% |
| static 60/30/10 (replay convention, no cost) | $967 | -1.7% | 51.5% | 0.23 | 0.33 | -57.1% | 0.000 | 0 | 10% |
| equal weight (replay convention, no cost) | $996 | -0.2% | 39.6% | 0.20 | 0.28 | -45.6% | 0.003 | 0 | 33% |
| 1wk momentum (replay convention, no cost) | $912 | -4.5% | 62.0% | 0.24 | 0.36 | -59.8% | 0.463 | 0 | 0% |
| vol-targeted static 45% / 13w (10 bps) | $1,089 | 4.4% | 42.9% | 0.32 | 0.46 | -49.5% | 0.027 | 28 | 25% |
| trend/momentum rule (10 bps) | $1,026 | 1.3% | 33.0% | 0.20 | 0.32 | -40.8% | 0.134 | 139 | 40% |
| CPM 8-seed mean (replay baseline, no explicit cost) | $1,016 | 0.8% | 37.7% | 0.21 | 0.30 | -43.6% | 0.025 | 0 | 35% |
| BTC buy & hold (replay convention, no cost) | $1,029 | 1.4% | 54.5% | 0.30 | 0.45 | -62.1% | 0.004 | 0 | 0% |
| ETH buy & hold (replay convention, no cost) | $703 | -16.3% | 68.3% | 0.10 | 0.14 | -68.6% | 0.007 | 0 | 0% |

Combined causal OOS JSON range (2022-01-06 → 2026-12-17, 258 weekly transitions, continuous from 2022-01-06): final $981, CAGR -0.4%, vol 37.8%, Sharpe 0.18, Sortino 0.26, Max DD -50.2%, turnover 0.011/wk, cost 14 bps/yr (matches JSON `frames`).

### Seed distribution (PPO v0 raw selected, 8 seeds)

| Seed | Test Final $ | Test CAGR | Test Sharpe | Test Sortino | Test MaxDD | Test turnover | Mean USD | Val Final $ |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | $1,004 | 0.1% | 0.18 | 0.25 | -48.6% | 0.013 | 32% | $1,015 |
| 1 | $977 | -0.8% | 0.17 | 0.24 | -50.9% | 0.016 | 28% | $988 |
| 2 | $970 | -1.0% | 0.16 | 0.22 | -50.2% | 0.009 | 31% | $1,013 |
| 3 | $1,027 | 0.9% | 0.20 | 0.28 | -47.1% | 0.015 | 33% | $1,021 |
| 4 | $966 | -1.2% | 0.16 | 0.22 | -51.3% | 0.010 | 29% | $989 |
| 5 | $996 | -0.1% | 0.17 | 0.24 | -47.7% | 0.012 | 33% | $1,002 |
| 6 | $974 | -0.9% | 0.16 | 0.22 | -50.9% | 0.021 | 30% | $998 |
| 7 | $936 | -2.2% | 0.15 | 0.20 | -54.4% | 0.009 | 24% | $967 |

| Metric | Test mean | Test min | Test median | Test max | Val mean | Val min | Val median | Val max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Final $ | 981 | 936 | 975 | 1,027 | 999 | 967 | 1,000 | 1,021 |
| CAGR | -0.7% | -2.2% | -0.8% | 0.9% | -0.1% | -1.7% | -0.0% | 1.1% |
| Sharpe | 0.17 | 0.15 | 0.16 | 0.20 | 0.20 | 0.18 | 0.20 | 0.22 |
| Sortino | 0.24 | 0.20 | 0.23 | 0.28 | 0.29 | 0.26 | 0.28 | 0.31 |
| Max DD | -50.2% | -54.4% | -50.5% | -47.1% | -45.5% | -49.5% | -44.9% | -42.8% |
| Turnover/wk | 0.013 | 0.009 | 0.012 | 0.021 | 0.016 | 0.011 | 0.015 | 0.022 |
| Cost bps/yr | 14 | 10 | 13 | 21 | 16 | 11 | 15 | 23 |

CPM 8-seed test finals range $926–$1,046 (mean-of-curves shown in table); val range $981–$1,071.

## 6. Ablations

| Variant / ablation | Split | Final $ | CAGR | Vol | Sharpe | Sortino | Max DD | Turnover/wk | Cost bps/yr |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| PPO v0 raw selected (reg@60) | test | $981 | -0.6% | 36.7% | 0.17 | 0.23 | -50.2% | 0.011 | 14 |
| PPO v0 raw selected (reg@60) | val | $999 | -0.0% | 39.7% | 0.20 | 0.29 | -45.5% | 0.014 | 16 |
| PPO v0 + risk gate `vol_0.45_0.90_0.05` (val-tuned variant) | test | $830 | -6.1% | 31.7% | -0.04 | -0.05 | -51.1% | 0.040 | 42 |
| PPO v0 + risk gate `vol_0.45_0.90_0.05` (val-tuned variant) | val | $1,088 | 4.4% | 29.8% | 0.29 | 0.44 | -36.7% | 0.038 | 40 |
| Other candidate (dd5@20, raw) | test | $974 | -0.9% | 35.5% | 0.15 | 0.21 | -49.5% | 0.007 | 12 |
| Other candidate (dd5@20, raw) | val | $994 | -0.3% | 40.1% | 0.20 | 0.28 | -46.1% | 0.008 | 13 |
| Unregularized base config (240 upd, raw) | test | $868 | -4.7% | 45.9% | 0.13 | 0.18 | -61.3% | 0.065 | 81 |
| Unregularized base config (240 upd, raw) | val | $873 | -6.6% | 48.8% | 0.11 | 0.16 | -56.8% | 0.067 | 85 |

Cost sensitivity of the frozen selected policy on locked test (actions unchanged; only cost assumption changes):

| Cost assumption | Test Final $ | CAGR | Sharpe | Max DD |
|---|---:|---:|---:|---:|
| 0 bps L1 rebalance | $985 | -0.5% | 0.17 | -50.1% |
| 10 bps L1 rebalance | $981 | -0.6% | 0.17 | -50.2% |
| 25 bps L1 rebalance | $975 | -0.8% | 0.16 | -50.3% |

Ablation interpretation: the unregularized base config (no drawdown penalty, hidden=64) overfits the 2016-2021 crypto bull regime and chases volatile timing that transfers poorly (test $868, val $873, turnover 0.065/wk). Regularization/entropy in the selected config lowers turnover (0.011/wk) and pulls the policy toward a diversified near-equal-weight allocation. The validation-tuned vol gate changed val by +$89 and test by -$151: test Sharpe -0.04 vs raw 0.17, test max drawdown -51.1% vs raw -50.2%. This is a clean example of validation overfitting in a hand-specified gate grid; it is excluded from the primary JSON series. See `ppo/artifacts/run_summary.json` for full numbers.

## 7. Baseline sanity check against known replay finals

| Baseline | Computed full-period final $ | Known replay final $ | Diff | Status |
|---|---:|---:|---:|---|
| static | $146,393.72 | $146,393.72 | -0.00 | OK |
| equal | $70,593.01 | $70,593.01 | -0.00 | OK |
| btc | $100,218.29 | $100,218.29 | +0.00 | OK |
| eth | $125,497.89 | $125,497.89 | +0.00 | OK |
| mom | $439,412.22 | $439,412.22 | +0.00 | OK |
| cpm_mean | $101,697.80 | $101,697.80 | -0.00 | OK |

Full-period sanity uses the same weekly return construction `W[e] = prod(close/open over 7 daily rows) - 1` and frame convention as `build_replay_dashboard.py`; static/equal/BTC/ETH/1wk-momentum match to floating-point rounding, CPM mean $101,697.80.

## 8. Verification and deliverables

- JSON contract / calendar / simplex / equity consistency verification: **PASSED** (`verify.py`).
- Delivered JSON: `scripts/cpm_replay/out/ppo_replay_data.json` — range 2022-01-06..2026-12-17, 259 weekly frames, seeds ['0', '1', '2', '3', '4', '5', '6', '7'], latest mean weights [0.3406, 0.3066, 0.3528].
- Checkpoints: `scripts/cpm_replay/ppo/checkpoints/ppo_v0_seed{0..7}.pt`; run summary: `scripts/cpm_replay/ppo/artifacts/run_summary.json`; run log: `scripts/cpm_replay/ppo/artifacts/run_log.txt`.
- Modules: `data.py`, `env.py`, `baselines.py`, `ppo.py`, `train_eval.py`, `runner.py`, `verify.py` under `scripts/cpm_replay/ppo/`.

## 9. Warnings and limitations

- **Research artifact only**, not live trading, not investment advice. Past backtest performance does not predict future returns.
- **Price-only v0:** no macro, sentiment, on-chain, or PanicRadar features; no claim about those features is made or tested.
- **Regime bias:** train 2016-2021 was a strong crypto bull market; 2022-2026 was much flatter/negative for BTC/ETH. A policy trained only on train is necessarily shaped by that regime, and the validation-selected gate/config may be tuned to the 2022-2023 bear/recovery.
- **Selection honesty:** validation (2022-2023) was used to choose config, stopping update, and gate; it is OOS wrt training but not untouched. Only the locked test (2024-2026) was untouched. Many candidate checkpoints/gates were compared on validation (multiple-comparison risk).
- **Cost model simplified:** L1 rebalance cost on PPO and rule baselines; static/equal/BTC/ETH/momentum/CPM replay curves have no explicit transaction cost, which flatters high-turnover baselines like 1wk momentum relative to a costed implementation. No slippage, market impact, taxes, funding, or borrow costs; no leverage/shorting by construction.
- **Weekly open-to-close slice convention:** follows the existing CPM replay (`close/open` over 7 daily rows) and frame calendar; it omits overnight/weekend gap returns, as does the existing replay.
- **Single frozen train-only policy:** no expanding-window retraining or full 552-frame walk-forward was run; 2016-2021 decisions are in-sample and excluded from the challenger JSON. Only 8 seeds and 154 locked-test weekly transitions; seed spread is material and reported.
- **Risk gate** is a hand-specified causal vol/trend overlay tuned on validation, not learned end-to-end; it can cut crypto exposure late/early and is not a guarantee of downside protection.

## 10. What passed / what failed (plainly)

- **Passed:** deterministic data alignment; causal feature construction and train-only scaling; exact baseline reproduction vs known replay finals; deterministic 8-seed training/retraining reproduction (max val eq diff 0.00e+00); JSON contract/calendar/simplex/equity verification; causal OOS delivery with clear split disclosure.
- **Did not pass / failed goal:** raw PPO v0 did not produce a decisive OOS return edge on the locked test. Seed-mean test final $981 vs trend rule $1,299, static $948, CPM mean $1,008, equal $980. The validation-selected risk-gate variant finished test at $830 (Sharpe -0.04, Max DD -51.1%), showing that the val-tuned gate does not reliably transfer to the locked test.
- **Seed dispersion:** raw PPO test finals range $936–$1,027 across 8 seeds (mean $981); this spread is large relative to differences among several benchmarks, so treat any ranking as noisy.

