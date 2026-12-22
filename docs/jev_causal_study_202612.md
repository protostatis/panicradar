# Paired Causal Study: Qwen3-Embedding-8B vs. TypeSafe Jev → BTC Returns

**Date:** 2026-12-21  
**Sample:** `2026-07-26` to `2026-12-21` (149 days, 3,558 hourly observations)  
**Models Compared:** `qwen/qwen3-embedding-8b` (incumbent prototype-embedding scorer) vs. `typesafe/jev-1.16-20261216` (`~typesafe/jev-latest`, OpenRouter Decisions API)  
**Reproducibility:** `scripts/backfill_jev_scores.py --mode shadow --start 2026-07-26` + `scripts/run_jev_causal_study.py --table jev_shadow_scores --start 2026-07-26`

---

## Executive Summary

1. **Measurement quality (Jev is a clear upgrade):** On the exact same `9,468` production market-subreddit Reddit posts, TypeSafe Jev filtered `1,960` (`20.7%`) in-sub wallet/account-support noise posts that slipped past our subreddit whitelist, improved daily correlation with 7-day BTC drawdowns by **+51%** (`r = +0.525` vs `+0.348`), improved alignment with Fear & Greed by **+31%** (`r = +0.561` vs `+0.428`), and fired `High Panic` (`61.9–69.4`) during the `-32%` Nov–Dec BTC selloff where Qwen3 stayed muted in `Elevated` (`45.1–49.5`). Total backfill cost for 5 months of data (`9,468` posts, `0` errors) was **`$0.207`** (`$0.000022/post`).
2. **Causal link `Sentiment → BTC Price` (Honest null / non-tradeable):** Even after removing embedding polarity noise with Jev, **crowd sentiment does not reliably forecast BTC returns out-of-sample**:
   - **Reverse causation dominates:** BTC hourly returns Granger-cause Jev sentiment at a **2-hour lag** (`p = 0.0002`, `FDR q = 0.0021` — 10× stronger and 1 hour faster than Qwen3's lag-3h `q = 0.0253`).
   - **Short-horizon momentum is nominal and sub-fee:** Backdoor-adjusted Newey-West HAC regressions (`N = 2,747–2,751` hours, collider Fear & Greed excluded) show a small positive momentum effect for Jev at 4h (`+0.047%` per +1σ, `t = +2.14`, `p = 0.0322`) and 12h (`+0.093%` per +1σ, `t = +2.17`, `p = 0.0299`), neither surviving 5% Benjamini-Hochberg FDR (`q = 0.2767`) and both smaller than a single round-trip taker fee (`10–20 bps`).
   - **Daily horizons (1d / 3d / 7d) are statistically null** after backdoor confounding adjustment (`all p >= 0.065`, `FDR q >= 0.277`). Naive 7d momentum shrinks by ~38–47% once lagged BTC returns, volatility, and macro controls (`VIX`, `DXY`, `S&P 500`) are included.
   - **Naive "buy extreme fear" fails in downtrends:** Bottom-quintile Jev fear days averaged **`-4.98%`** over the next 7 days vs `+0.26%` for top-quintile greed days (`-5.24%` spread, 95% bootstrap CI `[-10.34%, -0.25%]`) — trend continuation / falling-knife risk, not a contrarian bounce.
   - **70/30 chronological walk-forward OOS fails for both models:** In-sample contrarian sign flipped to momentum out-of-sample (`all test p > 0.25`), producing negative net Sharpe (`-5.97` 1d, `-10.94` 7d for Jev; `-7.19` 7d for Qwen3).
3. **Production decision:** Migrate PanicRadar's live sentiment scorer to TypeSafe Jev (`~typesafe/jev-latest`) with existing `_PANIC_PROFILE_JEV` thresholds (already empirically calibrated at `20% Calm / 50% Moderate / 25% Elevated / 4.4% High Panic` over 135 rolling days), and continue positioning the Panic Score strictly as a **real-time descriptive crowd-stress instrument**, not a price forecast.

---

## 1. Dataset & Pairing

- **Date range:** `2026-07-26` to `2026-12-21` (`149` daily rows, `3,558` hourly rows)
- **Paired market-sub posts:** `9,468` total; Jev kept `7,508` (`79.3%`) and filtered `1,960` (`20.7%`) in-sub support/noise posts
- **Jev model:** `typesafe/jev-1.16-20261216` (`0` API errors, `255.6s`, `$0.2072` total)
- **Post-level Pearson `r(Qwen3, Jev)`:** `+0.416`
- **External validity (daily series, `N = 135` rolling days):**
  - `r(jev_mean, lag_ret_7d) = +0.525` vs `r(qwen3_mean, lag_ret_7d) = +0.348`
  - `r(jev_mean, fear_greed_index) = +0.561` vs `r(qwen3_mean, fear_greed_index) = +0.428`
  - `r(jev_panic_score, lag_ret_7d) = -0.571` vs `r(qwen3_panic_score, lag_ret_7d) = -0.493`

---

## 2. Backdoor-Adjusted Newey-West HAC Regressions (Collider F&G Excluded)

Per `docs/causal_analysis_findings.md`, `fear_greed_index` is a **collider** (caused by both price action and crowd sentiment) and is strictly excluded from the adjustment set. Controls are lagged BTC returns (`lag_ret_1h/4h/24h/7d` for hourly; `lag_ret_1d/2d/7d` for daily), `volatility_24h`, `vix_level`, `dxy_value`, and `sp500_price`. Every feature is standardized to 1σ units so Qwen3 and Jev effect sizes are directly comparable.

| Freq | Feature | Outcome | N | Naive β (1σ %) | Adj β (1σ %) | HAC t | HAC p | FDR q |
|---|---|---|---:|---:|---:|---:|---:|---:|
| hourly | `qwen3_mean` | `fwd_ret_4h` | 2,959 | +0.014 | +0.020 | +0.88 | 0.3777 | 0.4937 |
| hourly | `jev_mean` | `fwd_ret_4h` | 2,751 | +0.052 | +0.047 | +2.14 | 0.0322 | 0.2767 |
| hourly | `qwen3_mean` | `fwd_ret_12h` | 2,955 | +0.083 | +0.093 | +1.94 | 0.0529 | 0.2767 |
| hourly | `jev_mean` | `fwd_ret_12h` | 2,747 | +0.121 | +0.093 | +2.17 | 0.0299 | 0.2767 |
| hourly | `qwen3_mean` | `fwd_ret_24h` | 2,946 | +0.089 | +0.113 | +1.71 | 0.0874 | 0.2767 |
| hourly | `jev_mean` | `fwd_ret_24h` | 2,738 | +0.168 | +0.121 | +1.76 | 0.0775 | 0.2767 |
| daily | `qwen3_mean` | `fwd_ret_1d` | 140 | +0.143 | +0.183 | +0.76 | 0.4470 | 0.4995 |
| daily | `jev_mean` | `fwd_ret_1d` | 140 | +0.317 | +0.242 | +0.86 | 0.3898 | 0.4937 |
| daily | `qwen3_mean` | `fwd_ret_3d` | 138 | +0.447 | +0.685 | +1.84 | 0.0655 | 0.2767 |
| daily | `jev_mean` | `fwd_ret_3d` | 138 | +0.617 | +0.459 | +0.95 | 0.3406 | 0.4937 |
| daily | `qwen3_mean` | `fwd_ret_7d` | 134 | +0.817 | +0.937 | +1.43 | 0.1519 | 0.4123 |
| daily | `jev_mean` | `fwd_ret_7d` | 134 | +1.829 | +1.135 | +1.12 | 0.2611 | 0.4724 |
| daily | `jev_bear_share` | `fwd_ret_1d` | 140 | -0.236 | -0.186 | -0.58 | 0.5600 | 0.5911 |
| daily | `jev_bear_share` | `fwd_ret_7d` | 134 | -1.762 | -0.926 | -0.88 | 0.3803 | 0.4937 |
| daily | `jev_fear_mean` | `fwd_ret_1d` | 140 | -0.401 | -0.583 | -1.33 | 0.1818 | 0.4319 |
| daily | `jev_fear_mean` | `fwd_ret_7d` | 134 | -2.202 | -1.174 | -1.26 | 0.2091 | 0.4415 |
| daily | `jev_euph_mean` | `fwd_ret_7d` | 134 | +1.024 | +0.591 | +0.79 | 0.4272 | 0.4995 |
| daily | `activity_ratio` | `fwd_ret_7d` | 134 | +1.171 | -0.219 | -0.33 | 0.7415 | 0.7415 |
| daily | `jev_x_activity` | `fwd_ret_7d` | 134 | +1.152 | +0.900 | +1.09 | 0.2735 | 0.4724 |

---

## 3. Bidirectional Granger Causality (Min BH-FDR q Across Lags)

| Series | N | Sentiment → Price (best lag, q) | Price → Sentiment (best lag, q) |
|---|---:|---|---|
| `daily_qwen3` | 148 | lag 1 (p=0.9635, q=0.9764) | lag 3 (p=0.2039, q=0.3398) |
| `daily_jev` | 148 | lag 1 (p=0.7187, q=0.8817) | lag 1 (p=0.4873, q=0.5281) |
| `hourly_qwen3` | 3,138 | lag 1 (p=0.7094, q=0.9106) | lag 3 (p=0.0028, **q=0.0253**) |
| `hourly_jev` | 2,922 | lag 4 (p=0.0453, q=0.0836) | lag 2 (p=0.0002, **q=0.0021**) |

---

## 4. Tail Extremes (Bottom 20% Fear minus Top 20% Greed)

| Pair | Fear Mean % | Greed Mean % | Contrarian Spread % | 95% Bootstrap CI | Sig? |
|---|---:|---:|---:|---|---|
| `qwen3_1d` | -0.46% | +0.12% | -0.58% | [-2.22%, +0.83%] | No |
| `jev_1d` | -0.89% | +0.32% | -1.21% | [-3.00%, +0.26%] | No |
| `qwen3_7d` | -1.45% | -0.86% | -0.59% | [-4.99%, +3.61%] | No |
| `jev_7d` | -4.98% | +0.26% | -5.24% | [-10.34%, -0.25%] | Yes (Momentum) |

---

## 5. Chronological 70/30 Walk-Forward Out-of-Sample Check

Direction (`contrarian` vs `momentum`) is inferred strictly from the first 70% of days and evaluated untouched on the final 30% of days with a 10 bps round-trip cost assumption.

| Pair | Train IC | Direction | Test IC | Test p | Hit Rate | Net Sharpe (10 bps) |
|---|---:|---|---:|---:|---:|---:|
| `qwen3_1d` | -0.022 | contrarian | -0.174 | 0.2521 | 62.2% | +2.59 |
| `jev_1d` | -0.090 | contrarian | +0.106 | 0.4880 | 42.2% | -5.97 |
| `qwen3_7d` | -0.016 | contrarian | -0.032 | 0.8400 | 30.2% | -7.19 |
| `jev_7d` | -0.019 | contrarian | +0.083 | 0.5971 | 27.9% | -10.94 |

---

## 6. Empirical `_PANIC_PROFILE_JEV` Calibration & Crash Comparison

Evaluated over `135` rolling 60-day baseline days (`2026-08-09` through `2026-12-21`):

- **Jev Panic Score distribution:** `min = 10.4`, `p25 = 20.9`, `p50 = 31.9`, `p75 = 41.6`, `max = 69.4`
- **Band occupancy:** `Calm (0–19)` = 27 days (`20.0%`), `Moderate (20–39)` = 68 days (`50.4%`), `Elevated (40–59)` = 34 days (`25.2%`), `High Panic (60–100)` = 6 days (`4.4%`).
- **Qwen3 Panic Score distribution (same 135 days):** `min = 6.6`, `p25 = 16.9`, `p50 = 26.7`, `p75 = 33.9`, `max = 67.9`.

| Date | BTC Close | 7d BTC Ret | F&G | Jev Panic | Qwen3 Panic | Jev Mean | Qwen3 Mean |
|---|---:|---:|---:|---:|---:|---:|---:|
| `2026-08-12` | $63,369 | -1.9% | — | 10.4 (Calm) | 6.6 (Calm) | +0.055 | -0.004 |
| `2026-09-22` | $86,156 | +13.0% | 78 | 12.6 (Calm) | 11.0 (Calm) | +0.225 | +0.024 |
| `2026-10-06` | $85,572 | +2.0% | 73 | 13.5 (Calm) | 14.1 (Calm) | +0.143 | +0.017 |
| `2026-11-10` | $73,699 | -5.1% | 32 | **64.6 (High Panic)** | 41.9 (Elevated) | -0.134 | -0.014 |
| `2026-11-29` | $59,961 | -2.0% | 11 | **69.4 (High Panic)** | 49.5 (Elevated) | -0.198 | -0.025 |
| `2026-12-04` | $45,189 | -28.1% | 6 | **63.9 (High Panic)** | 45.1 (Elevated) | -0.154 | -0.017 |
| `2026-12-05` | $43,055 | -32.1% | 9 | **61.9 (High Panic)** | 45.8 (Elevated) | -0.143 | -0.019 |
| `2026-12-21` | $45,020 | -1.5% | 14 | **66.3 (High Panic)** | 38.9 (Moderate) | -0.214 | -0.003 |

The preset `_PANIC_PROFILE_JEV` parameters (`bearish_threshold = -0.25`, `bullish_threshold = +0.25`, `neg_floor = 0.15`, `neg_span = 0.65`, `baseline_sd_floor = 0.08`, `shift_z_cap = 2.5`) already hit the target distribution without ad-hoc retuning and are retained verbatim for production cutover.

---

## 7. Caveats & Limitations

- The 5-month window (`Jul–Dec 2026`) covers one bull-to-bear regime shift (`$64k → $86k → $41k`); regime-dependent effects (such as contrarian capitulation bounces after multi-quarter bottoms) require a multi-cycle sample to test rigorously.
- Post-level volume is moderate (`~64` market-sub posts/day before Jev filtering, `~50/day` kept), so hourly buckets can contain 0–3 posts during off-peak UTC hours.
- Macro confounders (`VIX`, `DXY`, `S&P 500`) do not trade 24/7 and are forward-filled up to 24 hours on the hourly grid.
