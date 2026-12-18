# Research Protocol: PPO Portfolio-Allocation Challenger (v0)

**Status:** pre-registration draft, price-only v0. Research only — not investment
advice, not a live strategy, no capital deployment. Companion artifacts:
`scripts/cpm_replay/README.md`, `datasets/`, `analyze_seeds.py`,
`build_replay_dashboard.py`.

## 1. Objective and hypotheses

Test whether a PPO allocator over **BTC / ETH / USD (weekly, no leverage)**
adds net risk-adjusted value beyond simple rules and the existing CPM replay,
and isolate which components (regime conditioning, PPO adaptivity,
PanicRadar/macro features) actually carry signal.

Current context (gross, no-cost replay, 2016-05-26 → 2026-12-17, 552 frames):
CPM 8-seed mean final \$101,698 (range \$90,257–\$119,359; max DD −66.4%,
Sharpe 1.06); static 60/30/10 \$146,394 (−79.3% DD, Sharpe 1.04); equal weight
\$70,593; 1wk momentum \$439,412; BTC \$100,218; ETH \$125,498. The replay
glossary already notes that 2022–2026 active timing added nothing measurable
over equal weight and the smoother ride came mainly from cash.

- **Null (H0):** any apparent PPO benefit is explained by a simple cash/vol
  overlay (risk-matched comparator). No edge beyond simpler rules.
- **H1:** PPO adaptive allocation improves net risk-adjusted utility vs the
  strongest simple comparator on locked test data.
- **H2:** Regime features and/or an explicit regime gate add incremental value
  beyond PPO without them and beyond gate + simple rule.
- **H3:** PanicRadar/macro signals add incremental value beyond price-only PPO
  **only after** a point-in-time (PIT) audit passes.

## 2. Scope and data provenance

**v0 is price-only.** Assets: BTC-USD, ETH-USD, USD. Weekly decision frames
follow the existing replay frame calendar: 552 Thursdays 00:00 UTC,
2016-05-26 → 2026-12-17, built from
`datasets/ticker_daily_extended.pqt` (daily OHLC, 2015-07-20 → 2026-12-17,
merged from `ticker_daily_base.pqt` + Coinbase candles via
`build_extended_data.py`) and aligned to `replay_today_ratio.pqt`. Note ETH has
fewer rows than BTC (3864 vs 4169) and the existing pipeline reindexes BTC on
ETH dates; ~44 weeks of pre-frame history exist, so 52-week features are masked
until enough history accumulates (no backfill).

**PIT audit checklist (required before any macro/PanicRadar feature):**
1. Store `event_time`, `published_at`, and `ingested_at` separately; features
   at frame `t` may use only records with `published_at`/`ingested_at ≤ t`.
2. Prefer immutable real-time snapshots; for macro series require first-release
   vintages (ALFRED-style), not latest-revised history.
3. Audit weekend/holiday/stale handling, timezone/UTC boundaries, publication
   lags; carry-forward only after publication with a max staleness limit.
4. `confounders` (`fear_greed_index`, `vix_level`, `dxy_value`) — verify
   coverage and release timing; treat as unverified until then. DXY, real
   yields, credit, stablecoin liquidity, funding, ETF flows are **not verified
   in repo** and excluded.
5. Sentiment/beliefs/source-weight series — verify publication vs ingestion
   time, scoring-model version, retroactive re-scoring, dedup/window rules, and
   that source weights are causal (no full-sample fit).
6. Label each feature **LIVE_ARCHIVED** (captured in real time, immutable) vs
   **RECONSTRUCTED** (backfilled from current sources). Confirmatory claims
   require LIVE_ARCHIVED or fully PIT-vetted data only.
7. Pre-register missing-data fallbacks: neutral/equal weight or fall back to
   gate/comparator; never zero-fill or interpolate pre-release; missing flags
   logged.

## 3. Primary endpoint and metrics

**Primary endpoint (one):** annualized **net Sharpe ratio** of weekly net
returns on the locked test window (rf = 0). **Decision-utility check:**
annualized certainty-equivalent return under CRRA γ=2 (secondary, must agree in
direction for a positive decision).

Secondary metrics: net CAGR, net Sortino, max drawdown and drawdown duration,
annualized vol, weekly one-way turnover, total cost drag, average crypto
exposure, mean weights, active return vs equal/static, seed distribution
(median, min–max, fraction beating comparator), episode concentration (share of
outperformance from top weeks/quarters). All metrics reported net unless
labeled.

**Execution conventions (must match benchmarks):**
- Headline convention mirrors existing replay: 7-day blocks of daily
  open→close compounded returns; weights chosen at frame `t` using information
  through frame `t` close earn week `t+1`; 551 weekly return transitions.
  Sensitivity: close→close returns including overnight gaps (PPO vs non-CPM
  baselines; CPM 8-seed outputs only exist on the original convention).
- Action: simplex via softmax/Dirichlet projected to caps `w_i ≥ 0`, `Σw = 1`,
  BTC ≤ 0.80, ETH ≤ 0.60; no leverage, no shorting. Evaluation uses policy mean
  action.
- Turnover from **drifted holdings**: `w_drift` from prior weights grown by
  realized returns; one-way turnover `T_t = 0.5 Σ|w_target − w_drift|`; cost
  `= 2c·T_t` with base one-way `c = 10 bps` (fee+slippage). Stress: 2× (20 bps);
  sweep 0/50 bps. Rebalance weekly to target (any no-trade band must be fixed
  in the locked config).
- Cash yield 0% base (matches repo USD=1.0); yield sensitivity only with a
  verified PIT T-bill series.
- Reward: pre-registered primary = weekly log(1 + r_net) minus turnover/risk
  penalty; alternative mean-variance-minus-costs is an ablation, not a
  post-hoc switch. Hyperparameters selected on validation only.

## 4. Splits and evaluation design

- **Train:** 2016-05-26 → 2021-12-31 (features/episodes only after warmup).
- **Validation:** 2022-01-01 → 2023-12-31 (model selection, reward/hyperparam
  grid, gate threshold selection).
- **Locked test:** 2024-01-01 → 2026-12-17. Single evaluation after spec lock.
- Retraining: nested/walk-forward (e.g., expanding or 156-week rolling window;
  retrain every 26 weeks) using only data ending ≥4 weeks before the evaluation
  segment. **4-week purge/embargo** at all split/fold boundaries. All scaling,
  imputation, feature selection fit on training data only.
- Locked spec frozen before test: git commit, config, seed list, feature list,
  reward, costs, gates, dataset hashes. Any change increments version; no
  silent retuning.
- **Not pristine:** 2024–2026 has already been inspected via the CPM dashboard.
  Treat locked-test results as quasi-confirmatory; require prospective shadow
  logging after freeze for confirmation.
- Statistics: paired block bootstrap (8–12 week blocks, 10k resamples, 90% CI)
  on weekly net returns; **deflated Sharpe ratio** adjusted for the total count
  of registered trials (configs, seeds, ablations, baselines); Holm correction
  for secondary claims; report every configuration and seed, including
  failures.

## 5. Baselines, ablations, and gates

Baselines: static 60/30/10; equal weight; 1wk momentum (existing rule);
vol-targeted static (60/30/10 crypto sleeve scaled by trailing realized vol to
pre-registered target, cash residual); CPM 8-seed mean (and per-seed spread);
supervised/contextual policy on identical features (e.g., ridge-predicted
returns → constrained allocation); regime-gate simple rule (causal trend/vol
risk-on/off crypto budget with static split inside). Tune simple comparators on
validation; strongest validation comparator becomes the bar.

Ablations (pre-list): PPO without gate, gate + simple rule, gate + PPO (2×2);
PPO vs supervised/contextual; feature groups (momentum only; +vol/drawdown;
+BTC/ETH ratio + current weights; +regime); reward variants; cost stress.
Seeds: 8 minimum, 20 if variance remains high; report all.

**Worthiness gates (all must pass; otherwise park/kill without re-testing):**
- **G1 Materiality:** on locked test, ΔSharpe_net vs strongest simple
  comparator ≥ **0.15** annualized and paired 90% block-bootstrap CI lower
  bound > 0; CE γ=2 improvement same sign.
- **G2 Cost stress:** at 2× costs, ΔSharpe_net remains > 0 (target ≥ 0.05);
  mean weekly one-way turnover ≤ 0.35; base annual cost drag ≤ 1.5%.
- **G3 Risk-matched (H0 test):** beats cash-diluted strongest comparator
  matched to PPO's realized vol (and separately matched average crypto
  exposure / max DD) by ≥ 0.10 Sharpe.
- **G4 Robustness:** beats comparator in ≥ 2 of 3 test calendar years and ≥ 60%
  of half-year folds; leave-one-quarter-out median ΔSharpe > 0; removing best
  week or best month retains positive ΔSharpe; median seed beats comparator and
  ≥ 60% of seeds do.
- **G5 Multiple testing:** deflated Sharpe p < 0.05 accounting for all trials.
- **G6 Incrementality:** H2 requires PPO+gate > PPO without gate **and** >
  gate+simple rule by ΔSharpe ≥ 0.10 (CI > 0); otherwise drop the gate/feature.
  H3 requires PIT audit pass, LIVE_ARCHIVED data, ΔSharpe ≥ 0.10 over price-only
  PPO, and DSR including new trials; otherwise drop.

Small-sample caveat: ~155 test weeks cannot prove small edges; wide CIs and
regime shift are expected. Gates are necessary, not sufficient. Fail = stop or
park, not "tune until it passes."

## 6. Decision log and governance

Log every weekly decision: UTC timestamp, frame date, model/commit/checkpoint
hash, feature snapshot hash and values, policy mean vs constrained target
weights, gate state and crypto budget, drifted weights, turnover, expected
cost, entropy/confidence, seed (and cross-seed dispersion), missing/fallback
flags, comparator weights, and frozen-version flag. Keep append-only logs.

Governance: research-lab placement under `scripts/cpm_replay/` (separate from
`/portfolio` live rules; label as research backtest); paper/research only; no
live capital or personalized advice; no overwriting existing `datasets/`
artifacts (`build_replay_dashboard.py` and `analyze_seeds.py` remain the
reproduction path for CPM benchmarks). Record data/model provenance and
licensing (Coinbase candle terms, no redistribution of restricted data), pinned
training environment, and checkpoint hashes.

## 7. Phased plan and non-goals

1. **Freeze** this protocol and price-only v0 config; implement harness with
   causality tests (future-shuffle, t+1 alignment, no leakage).
2. Train/validate 2016–2021 / 2022–2023 with baselines, ablations, 8–20 seeds;
   tune on validation only; lock spec.
3. One-shot locked test 2024–2026; run all gates; publish report including
   negatives.
4. Prospective shadow logging (paper) ≥26–52 weeks after freeze.
5. Only after PIT audit: test macro/PanicRadar features under H3 with a
   pre-registered short feature list.

What would change our mind: robust, multi-seed/multi-fold beat of risk-matched
best simple comparator surviving 2× costs and DSR; or, conversely, clean
failure due to cash/vol matching or gate+simple matching PPO. Non-goals:
leverage, shorts, derivatives, execution/market-impact engineering,
personalized advice, live capital, broad macro feature fishing, and naive
PPO meta-toggle over CPM weights.
