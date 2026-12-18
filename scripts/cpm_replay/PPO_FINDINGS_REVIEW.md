# Review: macro-conditioned PPO vs CPM replay and General-Portfolio-Manager

Independent review of the engineer's PPO spike (`ppo_lib.py`, `ppo_frozen.py`,
`ppo_walkforward.py`, `ppo_lagtest.py`, `analyze_ppo.py`, `ppo_runs/`).
Metrics below were reproduced from saved artifacts and re-cut against the
protocol splits in `RESEARCH_PROTOCOL.md`.

**Bottom line:** the macro-conditioned PPO is a promising research challenger
and the macro ablation is real, but the 2022–2026 outperformance does **not**
yet clear the protocol's locked-test (2024–2026) worthiness gates; split
advantages vs CPM are similar in validation and test (see below), and the
statistical uncertainty is too wide to call an edge. It should go into the
replay dashboard as a clearly labeled **research OOS challenger**, not as
validated performance.

## 1. What was reproduced (net, 10 bps per L1 turnover, OOS 2022-01-06 → 2026-12-17)

| Strategy | Final ($1k) | CAGR | Sharpe | MaxDD | Turnover/wk |
|---|---:|---:|---:|---:|---:|
| Static 60/30/10 | $853 | −3.1% | 0.18 | −59.9% | 0.020 |
| Equal weight | $916 | −1.8% | 0.14 | −48.5% | 0.029 |
| CPM 8-seed mean | $966 | −0.7% | 0.16 | −47.6% | 0.023 |
| Vol-target 40% 2:1 | $764 | −5.3% | 0.11 | −64.4% | 0.082 |
| 100% BTC | $989 | −0.2% | 0.25 | −63.5% | 0.000 |
| PPO frozen price-only (8 seeds) | $994 | −0.1% | 0.19 | −49.8% | 0.055 |
| PPO frozen macro (8 seeds) | $1,168 | +3.2% | 0.27 | −48.0% | 0.090 |
| PPO walk-forward price-only (5 seeds) | $936 | −1.3% | 0.16 | −50.8% | 0.035 |
| PPO walk-forward macro (5 seeds) | $1,157 | +3.0% | 0.26 | −48.5% | 0.106 |

Yearly net returns (frozen macro ensemble / CPM): 2022 −42.5 / −46.1,
2023 +82.6 / +77.7, 2024 +56.0 / +54.3, 2025 +6.9 / −1.9, 2026 −33.2 / −33.3.
Seed dispersion: frozen macro finals $882–$1,476 (mean $1,169); walk-forward
macro $1,003–$1,409; 200-iteration macro seeds 0–3 $1,041 / $2,152 / $1,232 /
$1,345 with turnover ~0.21 (vs ~0.09).

Macro ablation confirmed: price-only PPO ≈ $936–$994, macro PPO ≈ $1,157–$1,168.
The 1-day macro-lag test (5 seeds) averaged $1,148 (median $1,173, range
$815–$1,413), so same-day macro timing is not the whole story, but seed
dispersion is large.

## 2. Locked-test cut (2024-01-01 → 2026-12-17, 155 weeks)

This split was **not** isolated in the headline table; it matters because the
PPO config (`iters=100`) was selected while seeing the 2022–2026 OOS aggregate.

| Strategy | Final ($1k) | CAGR | Sharpe | Vol | MaxDD | Avg crypto |
|---|---:|---:|---:|---:|---:|---:|
| Static 60/30/10 | $957 | −1.5% | 0.19 | 44.4% | −59.9% | 90.0% |
| Equal weight | $977 | −0.8% | 0.15 | 34.6% | −48.5% | 66.7% |
| CPM 8-seed mean | $1,009 | +0.3% | 0.18 | 33.6% | −47.6% | 66.2% |
| Vol-target 40% 2:1 | $800 | −7.2% | 0.06 | 44.8% | −64.4% | 87.8% |
| 100% BTC | $1,052 | +1.7% | 0.27 | 46.4% | −63.2% | 100.0% |
| PPO frozen price-only (8 seeds) | $1,021 | +0.7% | 0.20 | 36.4% | −49.8% | 70.3% |
| **PPO frozen macro (8 seeds)** | **$1,112** | **+3.6%** | **0.28** | **35.5%** | **−48.0%** | **69.0%** |
| Static matched to 69% crypto | $1,020 | +0.7% | 0.19 | 34.0% | −49.1% | 69.0% |
| Static scaled to PPO vol (diagnostic) | $1,014 | +0.5% | 0.19 | 35.5% | −50.7% | — |

Validation (2022–2023): PPO frozen macro $1,050 / Sharpe 0.26 vs CPM $957 /
0.13, static $891 / 0.16, equal $937 / 0.12 — i.e. +$93 (~+9.7% relative) over
CPM. Locked test: PPO $1,112 vs CPM $1,009 — +$103 (~+10.2% relative). The
advantage over CPM is similar in both segments, not front-loaded in validation.
Within locked test, yearly wins vs CPM are small in 2024/2026 (+1.7 / +0.1 pts)
and larger in 2025 (+8.8 pts). Edge over matched-crypto static is ~+9 pts final
with Sharpe ~+0.09/+0.10 and CIs include zero (below).

Paired 8-week block-bootstrap ΔSharpe (90% CI), locked test:
- vs static 60/30/10: **+0.09 [−0.12, +0.25]**
- vs equal weight: **+0.13 [−0.00, +0.25]**
- vs CPM 8-seed mean: **+0.10 [−0.02, +0.22]**
- vs 100% BTC: **+0.01 [−0.46, +0.40]**

## 2b. Second PPO implementation and strongest simple comparator

A second, independently implemented price-only PPO v0 lives in
`scripts/cpm_replay/ppo/` (see `out/ppo_v0_report.md`). It was more protocol-
disciplined: validation-only selection, deterministic 8 seeds, 31/31 JSON
checks, and an honest failure report. Locked test (2024-01-04 → 2026-12-17,
154 transitions): PPO v0 raw **$981** / Sharpe 0.17 vs equal weight $980,
CPM mean $1,008, BTC $1,013, and a simple causal trend rule **$1,299** /
Sharpe 0.42 / MaxDD −40.9%. Validation-tuned risk gate overfit (test $830).

Crucially, the same simple trend rule (4w/26w momentum score; 60/30/10 when
positive, 10/10/80 when negative; 10 bps) is a stronger simple comparator than
the macro PPO spike on the same windows:

| Strategy | OOS 2021-12-30→2026-12-17 (259 transitions) | Locked test ~2024→2026 |
|---|---:|---:|
| Macro PPO frozen ensemble | $1,168 / Sharpe 0.27 / MaxDD −48.0% | $1,112 / 0.28 / −48.0% |
| Trend rule (10 bps) | **$1,248 / Sharpe 0.30 / MaxDD −40.9%** | **~$1,299–$1,316 / Sharpe 0.42–0.43 / −40.9%** |

So the hypothesis that price-only PPO wins is rejected; the macro features add
real lift vs price-only PPO, **but the protocol's strongest simple comparator
(G1: trend rule) still beats the late-start macro PPO on the 2022–2026 window**.

### 2c. Early walk-forward macro PPO (includes 2019–2021 up-market)

The frozen/late-start comparison misses 2016–2021. A new causal early
walk-forward (`ppo_macro/ppo_walkforward_early.py`, 4-week embargo, 2016–2018
warmup, yearly retrain 2019–2026, 8 seeds) covers 2018-12-27 → 2026-12-17 and
includes the 2019–2021 bull market. Net 10 bps, same-week exposure 47.1% vol:

| Strategy (2018-12-27 → 2026-12-17, net, 416 transitions) | Final $1k | CAGR | Sharpe | MaxDD |
|---|---:|---:|---:|---:|
| **PPO macro WF early (8 seeds)** | **$14,663** | **39.9%** | **0.95** | **−55.2%** |
| Static 60/30/10 | $13,662 | 38.7% | 0.86 | −68.5% |
| Equal weight | $9,452 | 32.4% | 0.85 | −56.2% |
| CPM 8-seed mean | $9,712 | 32.9% | 0.86 | −55.4% |
| BTC | $12,964 | 37.7% | 0.84 | −73.4% |
| ETH | $12,733 | 37.4% | 0.80 | −77.4% |
| 1wk momentum | $17,692 | 43.2% | 0.87 | −79.4% |
| 4w/26w trend rule (10 bps) | $12,918 | 37.7% | 0.88 | −56.8% |

Seed finals range $9,229–$20,489 (mean $14,663). This is the more exciting and
fairer full-up-cycle comparison: PPO beats static/CPM/equal/BTC/ETH/trend on
Sharpe with lower drawdown than all except equal/CPM; momentum ends higher but
with −79.4% drawdown and lower Sharpe.

**Full-timeline static warmup:** for the replay, the exporter prepends a
declared static 60/30/10 warmup from 2016-05-26 through 2018-12-20 (static
reaches $10,715 at 2018-12-27), then compounds that base with active PPO from
2019 onward. The PPO line therefore overlaps static exactly until 2018-12-27
and shares the same starting capital. Full-period (2016-05-26 → 2026-12-17,
552 frames) ensemble final: **$157,122** vs static $146,394, CPM $101,698,
equal $70,593, BTC $100,218, ETH $125,498, 1wk momentum $439,412 (seed finals
$98,889–$219,544). Pre-2019 is static policy, not active PPO. Caveats remain: this early walk-forward
is a new research variant (not the pre-registered frozen spec), hyperparameters
were not validation-selected, macro data PIT audit is still pending, no
deflated-Sharpe/block-bootstrap/DSR gates have been run, and seed dispersion is
wide. Treat as promising research, not validated performance.

The replay dashboard currently includes static/equal/1wk momentum/BTC/ETH/CPM
but not this 4w/26w trend rule; adding it to the replay baseline set is the
next fair-comparison fix.

## 3. Protocol gate status (provisional)

| Gate | Status on locked test | Notes |
|---|---|---|
| G1 ΔSharpe ≥0.15 vs strongest simple comparator, CI>0 | **Not met** | Trend rule is strongest simple comparator (Sharpe 0.30 OOS / 0.42 test) and beats macro PPO; vs BTC +0.01, static +0.09, CPM +0.10; all CIs include 0. |
| G2 cost stress (2×) | Likely pass | Turnover ~0.09 (frozen macro); 200-iter runs ~0.21. |
| G3 risk-matched comparator +0.10 Sharpe | **Not clearly met** | Matched-crypto static $1,020 / 0.19 vs PPO $1,112 / 0.28 (+0.09). |
| G4 robustness (years/folds/seeds) | Mixed | Test yearly wins vs CPM mostly small (2024 +56.0 vs 54.3, 2025 +6.9 vs −1.9, 2026 ≈ flat); 6/8 seeds beat CPM OOS. |
| G5 deflated Sharpe p<0.05 | **Not computed** | Must account for 100/200-iter and feature/config trials. |
| G6 incrementality | **Not run** | Need macro feature-group ablation and gate+simple-rule vs gate+PPO. |

Hyperparameter risk: 100-iteration config is not pre-registered as validated;
200-iteration seeds vary widely ($1,041–$2,152) with 2× turnover. Treat as
exploratory until config is frozen on validation only.

## 4. Data and implementation caveats

- **Macro provenance and alignment:** `macro_daily.pqt` comes from yfinance
  (`^VIX`, `DX-Y.NYB`, `^TNX`, `^GSPC`) downloaded 2026-12-18, 2,700 rows
  2016-04-01→2026-12-17, no NaNs. It is reconstructed current history, not a
  vintage/point-in-time archive. `build_features` defaults to `macro_lag_days=0`
  and reindexes with `ffill` on the frame date; if a macro observation exists on
  that date it uses that same-date US close. The frame date labels the last UTC
  daily candle in the 7-day slice (which closes at the next 00:00 UTC), while
  same-date US macro closes (~20:00–21:00 UTC) precede that cutoff — so it is
  not automatically lookahead, but the date label is **not** a literal Thursday
  00:00 UTC decision timestamp. The conservative 1-day lag run
  (`macro_lag_days=1`; 5 seeds, mean $1,148, median $1,173, range $815–$1,413)
  is encouraging; a PIT audit with explicit event/availability timestamps is
  still required before H3 confirmatory claims.
- **Feature construction:** `macro_risk = vix_z − 20*spx_r4 + 20*dxy_r4` is a
  hand-designed composite; need per-feature ablations and a simple macro rule
  baseline (e.g. VIX/trend risk gate) to show PPO adds value over the features.
- **Walk-forward embargo:** `ppo_walkforward.py` retrains each year but does not
  apply the protocol's 4-week purge/embargo; add before locked rerun.
- **Test contamination:** 2022–2026 and the save artifacts have already been
  inspected; the locked test must be treated as quasi-confirmatory with a frozen
  spec and deflated multiple-testing accounting; prospective shadow logging is
  still needed.
- **CPM baseline:** `analyze_ppo.py` simulates the mean of 8 seed *weights*;
  the replay UI uses the mean of 8 seed *equity paths*. Small difference; use
  one consistent baseline definition in final evaluation.
- **General-Portfolio-Manager comparison:** the audit conclusions in the
  engineer's report match our earlier review (full-sample min-max leakage,
  non-canonical one-step actor update, no costs, static end-of-training weights
  called test performance, non-reproducible data pull). Borrow only its useful
  ideas (broader universe, a few orthogonal TA inputs such as ATR/ADX/OBV,
  classical optimizers as comparison portfolios), not its code or evaluation.

## 5. How to leverage this work

1. **Bring the macro PPO into the repo as a research artifact** under
   `scripts/cpm_replay/` (code + `macro_daily.pqt` + seed runs), replacing the
   weaker price-only v0 as the primary challenger evidence, with a reproducible
   frozen/walk-forward command and pinned env.
2. **Dashboard:** export the **frozen macro 8-seed ensemble** (causal OOS
   decision frame starts 2021-12-30; first return week ends 2022-01-06) as the
   replay challenger JSON, clearly labeled "PPO macro v0 — research OOS,
   8-seed ensemble, net 10 bps, not validated". Show seed band and the OOS
   window; the replay was updated so selecting the challenger switches all
   charts/controls/leaderboard to the common OOS window rebased to $1,000 at
   2021-12-30 (no late-start mixed-window view). Keep the full CPM replay in
   Policy = CPM AI. Use walk-forward macro (5 seeds) as a secondary check in
   the report; include seed dispersion. The price-only PPO v0 artifact
   (`out/ppo_replay_data.json`) is a separate clean implementation/ablation;
   the early walk-forward challenger (`out/ppo_macro_wf_early_replay_data.json`,
   552 frames 2016-05-26 → 2026-12-17 with declared 2016–2018 static 60/30/10
   warmup, 8 seeds) is now embedded in the public replay; original full
   2016–2026 timeline is the default and PPO overlaps static until 2018-12-27.
   Adding the 4w/26w trend rule as a replay baseline is still pending.
3. **Finish protocol gates before promoting the result:** freeze config, apply
   4-week embargo, compute deflated Sharpe/block bootstrap, add macro feature
   ablations + simple macro rule baseline + matched-risk comparator, evaluate
   on locked 2024–2026 only, and log all 100/200-iter trials. Only after those
   pass should any "PPO adds value" claim move from research lab to user-facing
   product copy.
4. **Data path:** run a PIT audit for macro series (release timing/vintages) and
   only then add PanicRadar sentiment/beliefs/source-weight features; keep
   `macro_daily.pqt` refreshed via a versioned fetcher (current data is
   reconstructed, not archived).
5. **Backlog from GPM:** after the current protocol, consider expanding the
   universe (add SPY/BND/GLD or a rates/credit proxy) and a handful of TA
   features (ATR, ADX, OBV), plus classical optimizers as benchmarks — not as a
   substitute for the current clean harness.
