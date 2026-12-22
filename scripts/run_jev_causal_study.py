#!/usr/bin/env python3
"""Paired causal study: Qwen3-Embedding-8B vs TypeSafe Jev -> BTC Price Returns.

Runs an identical causal & predictive evaluation battery on exact raw_id-paired
market-discussion Reddit posts stored in ``user_sentiment_scores`` (Qwen3) and
``jev_shadow_scores`` (Jev):

1. Stationarity (ADF) + Bidirectional Granger causality (hourly & daily lags)
   with Benjamini-Hochberg FDR multiple-testing correction.
2. Backdoor-adjusted Newey-West HAC OLS forward-return regressions at
   4h, 12h, 24h, 72h, and 7d horizons — conditioning ONLY on pre-treatment
   confounders (lagged BTC returns, volatility, 7d trend, VIX, DXY, S&P 500)
   and explicitly EXCLUDING collider Fear & Greed Index.
3. Feature decomposition & regime interaction (sentiment mean, bearish share,
   Jev fear/euphoria probability, activity_ratio, and Acute Panic vs Quiet Fear
   interaction).
4. Nonlinear tail contrarian spreads (bottom vs top decile/quintile with
   bootstrap 95% confidence intervals).
5. Strict chronological 70/30 walk-forward out-of-sample check.
6. Empirical 150-day Panic Score band calibration check for ``_PANIC_PROFILE_JEV``.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import sqlite3
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.tsa.stattools import adfuller, grangercausalitytests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from crypto_sentiment_crawler.source_taxonomy import sql_market_reddit_filter


def benjamini_hochberg(pvalues: list[float]) -> list[float]:
    """Compute Benjamini-Hochberg FDR q-values preserving input order."""
    m = len(pvalues)
    if m == 0:
        return []
    indexed = sorted(
        [(idx, p if (p is not None and np.isfinite(p)) else 1.0) for idx, p in enumerate(pvalues)],
        key=lambda x: x[1],
    )
    qvals = [1.0] * m
    prev_q = 1.0
    for rank in range(m, 0, -1):
        idx, p = indexed[rank - 1]
        q = min(prev_q, (p * m) / rank)
        qvals[idx] = min(1.0, max(0.0, q))
        prev_q = qvals[idx]
    return qvals


def load_paired_datasets(
    db_path: str,
    *,
    shadow_table: str = "jev_shadow_scores",
    start_date: str = "2026-07-26",
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Load paired post-level data and build aligned hourly & daily DataFrames."""
    if not shadow_table.replace("_", "").isalnum():
        raise ValueError(f"Unsafe shadow table: {shadow_table!r}")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    market_sql = sql_market_reddit_filter("sr.source")

    posts_df = pd.read_sql_query(
        f"""
        SELECT
            uss.raw_id,
            uss.timestamp,
            sr.source,
            uss.final_score AS qwen3_score,
            uss.fear_index AS qwen3_fear,
            uss.euphoria_index AS qwen3_euph,
            js.sentiment_score AS jev_score,
            js.market_relevance_prob AS jev_rel,
            js.is_market_relevant AS jev_is_rel,
            js.fear_prob AS jev_fear,
            js.euphoria_prob AS jev_euph,
            js.resolved_model AS jev_model
        FROM user_sentiment_scores uss
        JOIN sentiment_raw sr ON uss.raw_id = sr.id
        JOIN {shadow_table} js ON uss.raw_id = js.raw_id
        WHERE uss.timestamp >= ?
          AND uss.final_score IS NOT NULL
          AND {market_sql}
        ORDER BY uss.timestamp ASC
        """,
        conn,
        params=(start_date,),
    )

    price_df = pd.read_sql_query(
        """
        SELECT timestamp, price_usd
        FROM price_data
        WHERE UPPER(coin) = 'BTC'
          AND timestamp >= ?
          AND price_usd IS NOT NULL
          AND price_usd > 0
        ORDER BY timestamp ASC
        """,
        conn,
        params=(start_date,),
    )

    conf_df = pd.read_sql_query(
        """
        SELECT
            timestamp,
            fear_greed_index,
            vix_level,
            dxy_value,
            sp500_price,
            volatility_24h,
            btc_trend_7d
        FROM confounders
        WHERE timestamp >= ?
        ORDER BY timestamp ASC
        """,
        conn,
        params=(start_date,),
    )
    conn.close()

    if posts_df.empty or price_df.empty:
        raise ValueError("Insufficient paired posts or BTC price rows for causal study")

    posts_df["dt"] = pd.to_datetime(posts_df["timestamp"], utc=True, format="ISO8601")
    price_df["dt"] = pd.to_datetime(price_df["timestamp"], utc=True, format="ISO8601")
    if not conf_df.empty:
        conf_df["dt"] = pd.to_datetime(conf_df["timestamp"], utc=True, format="ISO8601")

    posts_df["hour"] = posts_df["dt"].dt.floor("h")
    posts_df["day"] = posts_df["dt"].dt.floor("D")
    price_df["hour"] = price_df["dt"].dt.floor("h")
    price_df["day"] = price_df["dt"].dt.floor("D")

    kept_jev = posts_df[posts_df["jev_is_rel"] == 1].copy()

    def _agg_bucket(df_all: pd.DataFrame, df_jev: pd.DataFrame, col: str) -> pd.DataFrame:
        q_agg = (
            df_all.groupby(col)
            .agg(
                qwen3_mean=("qwen3_score", "mean"),
                qwen3_bear_share=("qwen3_score", lambda s: float((s < -0.05).mean())),
                qwen3_neg_mean=(
                    "qwen3_score",
                    lambda s: float(s[s < 0].mean()) if (s < 0).any() else 0.0,
                ),
                qwen3_fear_rate=("qwen3_fear", lambda s: float((s > 0).mean())),
                post_count=("raw_id", "count"),
            )
            .reset_index()
        )
        j_agg = (
            df_jev.groupby(col)
            .agg(
                jev_mean=("jev_score", "mean"),
                jev_bear_share=("jev_score", lambda s: float((s <= -0.25).mean())),
                jev_neg_mean=(
                    "jev_score",
                    lambda s: float(s[s < 0].mean()) if (s < 0).any() else 0.0,
                ),
                jev_fear_mean=("jev_fear", "mean"),
                jev_euph_mean=("jev_euph", "mean"),
                jev_count=("raw_id", "count"),
            )
            .reset_index()
        )
        return q_agg.merge(j_agg, on=col, how="left")

    # Daily dataset
    daily_sent = _agg_bucket(posts_df, kept_jev, "day")
    daily_price = price_df.groupby("day")["price_usd"].last().rename("btc_price").reset_index()
    daily = daily_price.merge(daily_sent, on="day", how="left").sort_values("day").reset_index(
        drop=True
    )
    if not conf_df.empty:
        conf_df["day"] = conf_df["dt"].dt.floor("D")
        daily_conf = (
            conf_df.groupby("day")[
                [
                    "fear_greed_index",
                    "vix_level",
                    "dxy_value",
                    "sp500_price",
                    "volatility_24h",
                    "btc_trend_7d",
                ]
            ]
            .mean()
            .reset_index()
        )
        daily = daily.merge(daily_conf, on="day", how="left")

    daily["ret_1d"] = np.log(daily["btc_price"] / daily["btc_price"].shift(1)) * 100.0
    daily["lag_ret_1d"] = daily["ret_1d"].shift(1)
    daily["lag_ret_2d"] = daily["ret_1d"].shift(2)
    daily["lag_ret_7d"] = np.log(daily["btc_price"] / daily["btc_price"].shift(7)) * 100.0
    daily["fwd_ret_1d"] = np.log(daily["btc_price"].shift(-1) / daily["btc_price"]) * 100.0
    daily["fwd_ret_3d"] = np.log(daily["btc_price"].shift(-3) / daily["btc_price"]) * 100.0
    daily["fwd_ret_7d"] = np.log(daily["btc_price"].shift(-7) / daily["btc_price"]) * 100.0
    daily["vol_med_60d"] = daily["post_count"].rolling(60, min_periods=7).median().shift(1)
    daily["activity_ratio"] = daily["post_count"] / daily["vol_med_60d"].replace(0, np.nan)
    daily["jev_x_activity"] = daily["jev_mean"] * daily["activity_ratio"]
    daily["qwen3_x_activity"] = daily["qwen3_mean"] * daily["activity_ratio"]

    # Hourly dataset (resampled cleanly to 1h grid for lag validity)
    hourly_sent = _agg_bucket(posts_df, kept_jev, "hour")
    hourly_price = price_df.groupby("hour")["price_usd"].last().rename("btc_price").reset_index()
    hourly = hourly_price.merge(hourly_sent, on="hour", how="left").sort_values("hour").reset_index(
        drop=True
    )
    if not conf_df.empty:
        conf_df["hour"] = conf_df["dt"].dt.floor("h")
        hourly_conf = (
            conf_df.groupby("hour")[
                [
                    "fear_greed_index",
                    "vix_level",
                    "dxy_value",
                    "sp500_price",
                    "volatility_24h",
                    "btc_trend_7d",
                ]
            ]
            .mean()
            .reset_index()
        )
        hourly = hourly.merge(hourly_conf, on="hour", how="left")
        for c in ("vix_level", "dxy_value", "sp500_price", "volatility_24h"):
            if c in hourly.columns:
                hourly[c] = hourly[c].ffill(limit=24)

    hourly["ret_1h"] = np.log(hourly["btc_price"] / hourly["btc_price"].shift(1)) * 100.0
    hourly["lag_ret_1h"] = hourly["ret_1h"].shift(1)
    hourly["lag_ret_4h"] = np.log(hourly["btc_price"] / hourly["btc_price"].shift(4)) * 100.0
    hourly["lag_ret_24h"] = np.log(hourly["btc_price"] / hourly["btc_price"].shift(24)) * 100.0
    hourly["lag_ret_7d"] = np.log(hourly["btc_price"] / hourly["btc_price"].shift(168)) * 100.0
    hourly["fwd_ret_4h"] = np.log(hourly["btc_price"].shift(-4) / hourly["btc_price"]) * 100.0
    hourly["fwd_ret_12h"] = np.log(hourly["btc_price"].shift(-12) / hourly["btc_price"]) * 100.0
    hourly["fwd_ret_24h"] = np.log(hourly["btc_price"].shift(-24) / hourly["btc_price"]) * 100.0

    meta = {
        "total_paired_market_posts": int(len(posts_df)),
        "jev_kept_market_posts": int(len(kept_jev)),
        "jev_filtered_in_sub_noise": int(len(posts_df) - len(kept_jev)),
        "start_date": str(posts_df["dt"].min().date()),
        "end_date": str(posts_df["dt"].max().date()),
        "daily_rows": int(len(daily)),
        "hourly_rows": int(len(hourly)),
        "jev_models": sorted(posts_df["jev_model"].dropna().unique().tolist()),
        "post_level_pearson_r": float(kept_jev["qwen3_score"].corr(kept_jev["jev_score"]))
        if len(kept_jev) > 2
        else None,
    }
    return hourly, daily, meta


def run_adf_check(series: pd.Series) -> dict[str, Any]:
    s = series.dropna()
    if len(s) < 20 or s.std() == 0:
        return {"n": int(len(s)), "pvalue": None, "stationary": None}
    stat, pval, *_ = adfuller(s, autolag="AIC")
    return {
        "n": int(len(s)),
        "stat": round(float(stat), 4),
        "pvalue": round(float(pval), 4),
        "stationary": bool(pval < 0.05),
    }


def run_bidirectional_granger(
    df: pd.DataFrame,
    *,
    sent_col: str,
    ret_col: str,
    max_lag: int,
) -> dict[str, Any]:
    sub = df[[sent_col, ret_col]].dropna()
    if len(sub) < max_lag * 3 + 10:
        return {"error": f"Insufficient rows ({len(sub)}) for max_lag={max_lag}"}

    def _run_dir(y_col: str, x_col: str) -> dict[int, dict[str, float]]:
        with contextlib.redirect_stdout(io.StringIO()):
            res = grangercausalitytests(sub[[y_col, x_col]], maxlag=max_lag)
        out = {}
        for lag, vals in res.items():
            f_stat, pval, _, _ = vals[0]["ssr_ftest"]
            out[int(lag)] = {"f_stat": round(float(f_stat), 4), "pvalue": float(pval)}
        return out

    try:
        s_to_p = _run_dir(ret_col, sent_col)
        p_to_s = _run_dir(sent_col, ret_col)
    except Exception as exc:
        return {"n_obs": int(len(sub)), "error": f"Granger test infeasible: {exc}"}
    return {
        "n_obs": int(len(sub)),
        "sent_to_price": s_to_p,
        "price_to_sent": p_to_s,
    }


def run_hac_regression(
    df: pd.DataFrame,
    *,
    feature: str,
    outcome: str,
    controls: list[str],
    hac_lags: int,
) -> dict[str, Any]:
    """Run naive vs backdoor-adjusted Newey-West HAC OLS (standardized feature)."""
    min_cov = max(30, int(0.5 * len(df)))
    avail_controls = [
        c for c in controls if c in df.columns and df[c].notna().sum() >= min_cov
    ]
    cols = [feature, outcome] + avail_controls
    sub = df[cols].dropna().copy()
    if len(sub) < max(30, len(avail_controls) + 10) or sub[feature].std() == 0:
        return {"n": int(len(sub)), "error": "Insufficient non-null observations"}

    # Standardize feature to 1-SD units so beta is comparable across Qwen3 vs Jev!
    sub["_x_std"] = (sub[feature] - sub[feature].mean()) / sub[feature].std()
    y = sub[outcome]

    # Naive
    x_naive = sm.add_constant(sub[["_x_std"]])
    m_naive = sm.OLS(y, x_naive).fit(cov_type="HAC", cov_kwds={"maxlags": hac_lags})

    # Adjusted (pre-treatment confounders only; excludes collider Fear & Greed)
    x_adj = sm.add_constant(sub[["_x_std"] + avail_controls])
    m_adj = sm.OLS(y, x_adj).fit(cov_type="HAC", cov_kwds={"maxlags": hac_lags})

    return {
        "n": int(len(sub)),
        "controls_used": avail_controls,
        "naive_beta_1sd_pct": round(float(m_naive.params["_x_std"]), 4),
        "naive_p": float(m_naive.pvalues["_x_std"]),
        "adj_beta_1sd_pct": round(float(m_adj.params["_x_std"]), 4),
        "adj_se": round(float(m_adj.bse["_x_std"]), 4),
        "adj_t": round(float(m_adj.tvalues["_x_std"]), 3),
        "adj_p": float(m_adj.pvalues["_x_std"]),
        "adj_r2": round(float(m_adj.rsquared_adj), 4),
    }


def run_tail_spread(
    df: pd.DataFrame,
    *,
    feature: str,
    outcome: str,
    q: float = 0.2,
    n_boot: int = 1000,
) -> dict[str, Any]:
    """Compare bottom-quantile (fear) vs top-quantile (greed) forward returns."""
    sub = df[[feature, outcome]].dropna()
    if len(sub) < 25:
        return {"n": int(len(sub)), "error": "Insufficient data"}
    lo_cut = sub[feature].quantile(q)
    hi_cut = sub[feature].quantile(1.0 - q)
    lo = sub[sub[feature] <= lo_cut][outcome].to_numpy()
    hi = sub[sub[feature] >= hi_cut][outcome].to_numpy()
    if len(lo) < 5 or len(hi) < 5:
        return {"n": int(len(sub)), "error": "Too few tail observations"}

    spread = float(lo.mean() - hi.mean())  # positive = contrarian (fear outperforms greed)
    rng = np.random.default_rng(42)
    boots = [
        float(
            rng.choice(lo, size=len(lo), replace=True).mean()
            - rng.choice(hi, size=len(hi), replace=True).mean()
        )
        for _ in range(n_boot)
    ]
    ci_lo, ci_hi = float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))
    return {
        "n_lo": int(len(lo)),
        "n_hi": int(len(hi)),
        "lo_mean_ret_pct": round(float(lo.mean()), 3),
        "hi_mean_ret_pct": round(float(hi.mean()), 3),
        "contrarian_spread_pct": round(spread, 3),
        "ci_95": [round(ci_lo, 3), round(ci_hi, 3)],
        "significant_95": bool(ci_lo > 0 or ci_hi < 0),
    }


def run_walkforward_oos(
    df: pd.DataFrame,
    *,
    feature: str,
    outcome: str,
    train_frac: float = 0.7,
    cost_bps: float = 10.0,
) -> dict[str, Any]:
    """Strict chronological 70/30 OOS test (sign determined solely on train split)."""
    sub = df[[feature, outcome]].dropna().reset_index(drop=True)
    if len(sub) < 30:
        return {"n": int(len(sub)), "error": "Insufficient data"}
    split = int(len(sub) * train_frac)
    train, test = sub.iloc[:split], sub.iloc[split:]
    if len(test) < 10 or train[feature].std() == 0 or test[feature].std() == 0:
        return {"n": int(len(sub)), "error": "Insufficient split variance"}

    train_ic, _ = stats.spearmanr(train[feature], train[outcome])
    direction = 1.0 if (np.isfinite(train_ic) and train_ic >= 0) else -1.0
    test_ic, test_p = stats.spearmanr(test[feature], test[outcome])

    # Simple long/flat or long/short timing signal using train median threshold
    med = float(train[feature].median())
    positions = np.where(direction * (test[feature].to_numpy() - med) > 0, 1.0, -1.0)
    gross = positions * test[outcome].to_numpy()
    turns = np.abs(np.diff(positions, prepend=0.0))
    net = gross - turns * (cost_bps / 100.0)
    hit_rate = float((gross > 0).mean())
    sharpe_net = (
        float(net.mean() / net.std() * math.sqrt(365)) if net.std() > 0 else 0.0
    )
    return {
        "n_train": int(len(train)),
        "n_test": int(len(test)),
        "train_ic": round(float(train_ic), 4),
        "inferred_direction": "momentum" if direction > 0 else "contrarian",
        "test_ic": round(float(test_ic), 4),
        "test_ic_p": round(float(test_p), 4),
        "test_hit_rate": round(hit_rate, 3),
        "test_net_sharpe_ann": round(sharpe_net, 2),
    }


def backtest_jev_panic_profile(daily: pd.DataFrame) -> dict[str, Any]:
    """Simulate `_PANIC_PROFILE_JEV` across the full paired daily series."""
    sub = daily.dropna(subset=["jev_mean"]).reset_index(drop=True)
    scores: list[tuple[str, float, str]] = []
    for idx in range(len(sub)):
        row = sub.iloc[idx]
        bear_pct = float(row.get("jev_bear_share") or 0.0)
        avg_neg = float(row.get("jev_neg_mean") or 0.0)
        fg = row.get("fear_greed_index")
        fear_rate = float(row.get("jev_fear_mean") or 0.0)
        mu = float(row["jev_mean"])

        comp_a = bear_pct * 25.0
        prev = sub.iloc[max(0, idx - 60) : idx]["jev_mean"].dropna()
        if len(prev) >= 7:
            base_mu = float(prev.mean())
            base_sd = max(float(prev.std()), 0.08)
            z = (base_mu - mu) / base_sd
            comp_b = min(25.0, max(0.0, (z / 2.5) * 25.0))
        else:
            comp_b = min(25.0, max(0.0, (-mu) / 0.125 * 25.0))
        comp_c = min(20.0, max(0.0, (abs(avg_neg) - 0.15) / 0.65 * 20.0)) if avg_neg else 0.0
        comp_d = (100.0 - float(fg)) / 100.0 * 25.0 if pd.notna(fg) else 0.0
        comp_e = min(5.0, fear_rate * 20.0)
        score = round(min(100.0, max(0.0, comp_a + comp_b + comp_c + comp_d + comp_e)), 1)
        band = (
            "High Panic"
            if score >= 60
            else "Elevated"
            if score >= 40
            else "Moderate"
            if score >= 20
            else "Calm"
        )
        if idx >= 14:
            scores.append((str(row["day"].date()), score, band))

    if not scores:
        return {"days": 0}
    vals = sorted(s[1] for s in scores)
    n = len(vals)
    bands = {
        b: sum(1 for _, _, lbl in scores if lbl == b)
        for b in ("Calm", "Moderate", "Elevated", "High Panic")
    }
    top_days = sorted(scores, key=lambda x: x[1], reverse=True)[:5]
    bot_days = sorted(scores, key=lambda x: x[1])[:5]
    return {
        "days": n,
        "min": vals[0],
        "p25": vals[int(0.25 * (n - 1))],
        "p50": vals[int(0.50 * (n - 1))],
        "p75": vals[int(0.75 * (n - 1))],
        "max": vals[-1],
        "bands": bands,
        "top_5_panic_days": top_days,
        "calmest_5_days": bot_days,
    }


def run_study(
    db_path: str,
    *,
    shadow_table: str = "jev_shadow_scores",
    start_date: str = "2026-07-26",
) -> dict[str, Any]:
    """Run the full Qwen3 vs Jev causal evaluation battery and return structured results."""
    hourly, daily, meta = load_paired_datasets(
        db_path, shadow_table=shadow_table, start_date=start_date
    )

    daily_controls = [
        "lag_ret_1d",
        "lag_ret_2d",
        "lag_ret_7d",
        "volatility_24h",
        "vix_level",
        "dxy_value",
        "sp500_price",
    ]
    hourly_controls = [
        "lag_ret_1h",
        "lag_ret_4h",
        "lag_ret_24h",
        "lag_ret_7d",
        "volatility_24h",
        "vix_level",
        "dxy_value",
        "sp500_price",
    ]

    # 1. Stationarity + Granger
    granger = {
        "daily_qwen3": run_bidirectional_granger(
            daily, sent_col="qwen3_mean", ret_col="ret_1d", max_lag=5
        ),
        "daily_jev": run_bidirectional_granger(
            daily, sent_col="jev_mean", ret_col="ret_1d", max_lag=5
        ),
        "hourly_qwen3": run_bidirectional_granger(
            hourly, sent_col="qwen3_mean", ret_col="ret_1h", max_lag=12
        ),
        "hourly_jev": run_bidirectional_granger(
            hourly, sent_col="jev_mean", ret_col="ret_1h", max_lag=12
        ),
    }

    # Apply BH-FDR across all tested Granger lags per family
    for key, gres in granger.items():
        if "error" in gres:
            continue
        for direction in ("sent_to_price", "price_to_sent"):
            lags = sorted(gres[direction].keys())
            qvals = benjamini_hochberg([gres[direction][lg]["pvalue"] for lg in lags])
            for lg, qv in zip(lags, qvals):
                gres[direction][lg]["fdr_q"] = round(qv, 4)

    # 2. Backdoor-adjusted HAC OLS across horizons & features
    hac_specs = [
        ("hourly", "qwen3_mean", "fwd_ret_4h", 4),
        ("hourly", "jev_mean", "fwd_ret_4h", 4),
        ("hourly", "qwen3_mean", "fwd_ret_12h", 12),
        ("hourly", "jev_mean", "fwd_ret_12h", 12),
        ("hourly", "qwen3_mean", "fwd_ret_24h", 24),
        ("hourly", "jev_mean", "fwd_ret_24h", 24),
        ("daily", "qwen3_mean", "fwd_ret_1d", 2),
        ("daily", "jev_mean", "fwd_ret_1d", 2),
        ("daily", "qwen3_mean", "fwd_ret_3d", 4),
        ("daily", "jev_mean", "fwd_ret_3d", 4),
        ("daily", "qwen3_mean", "fwd_ret_7d", 7),
        ("daily", "jev_mean", "fwd_ret_7d", 7),
        ("daily", "jev_bear_share", "fwd_ret_1d", 2),
        ("daily", "jev_bear_share", "fwd_ret_7d", 7),
        ("daily", "jev_fear_mean", "fwd_ret_1d", 2),
        ("daily", "jev_fear_mean", "fwd_ret_7d", 7),
        ("daily", "jev_euph_mean", "fwd_ret_7d", 7),
        ("daily", "activity_ratio", "fwd_ret_7d", 7),
        ("daily", "jev_x_activity", "fwd_ret_7d", 7),
    ]
    hac_results: list[dict[str, Any]] = []
    for freq, feat, out, lags in hac_specs:
        frame = hourly if freq == "hourly" else daily
        ctrls = hourly_controls if freq == "hourly" else daily_controls
        res = run_hac_regression(
            frame, feature=feat, outcome=out, controls=ctrls, hac_lags=lags
        )
        hac_results.append({"freq": freq, "feature": feat, "outcome": out, **res})

    valid_p = [r["adj_p"] if "adj_p" in r else 1.0 for r in hac_results]
    for rec, qv in zip(hac_results, benjamini_hochberg(valid_p)):
        if "adj_p" in rec:
            rec["adj_p"] = round(rec["adj_p"], 4)
            rec["naive_p"] = round(rec["naive_p"], 4)
            rec["fdr_q"] = round(qv, 4)

    # 3. Tail contrarian spreads
    tails = {
        "qwen3_1d": run_tail_spread(daily, feature="qwen3_mean", outcome="fwd_ret_1d"),
        "jev_1d": run_tail_spread(daily, feature="jev_mean", outcome="fwd_ret_1d"),
        "qwen3_7d": run_tail_spread(daily, feature="qwen3_mean", outcome="fwd_ret_7d"),
        "jev_7d": run_tail_spread(daily, feature="jev_mean", outcome="fwd_ret_7d"),
    }

    # 4. Walk-forward 70/30 OOS check
    oos = {
        "qwen3_1d": run_walkforward_oos(daily, feature="qwen3_mean", outcome="fwd_ret_1d"),
        "jev_1d": run_walkforward_oos(daily, feature="jev_mean", outcome="fwd_ret_1d"),
        "qwen3_7d": run_walkforward_oos(daily, feature="qwen3_mean", outcome="fwd_ret_7d"),
        "jev_7d": run_walkforward_oos(daily, feature="jev_mean", outcome="fwd_ret_7d"),
    }

    # 5. Empirical Panic Score band calibration on Jev
    panic_cal = backtest_jev_panic_profile(daily)

    return {
        "metadata": meta,
        "stationarity": {
            "daily_ret_1d": run_adf_check(daily["ret_1d"]),
            "daily_qwen3": run_adf_check(daily["qwen3_mean"]),
            "daily_jev": run_adf_check(daily["jev_mean"]),
        },
        "granger": granger,
        "backdoor_hac": hac_results,
        "tail_contrarian": tails,
        "walkforward_oos": oos,
        "jev_panic_calibration": panic_cal,
    }


def render_markdown(study: dict[str, Any]) -> str:
    """Format the causal study results as a transparent, anti-hype markdown report."""
    m = study["metadata"]
    lines = [
        "# Paired Causal Study: Qwen3-Embedding-8B vs. TypeSafe Jev → BTC Returns",
        "",
        "## 1. Dataset & Pairing",
        f"- **Date range:** `{m['start_date']}` to `{m['end_date']}` "
        f"({m['daily_rows']} daily rows, {m['hourly_rows']} hourly rows)",
        f"- **Paired market-sub posts:** `{m['total_paired_market_posts']}` total; "
        f"Jev kept `{m['jev_kept_market_posts']}` and filtered `{m['jev_filtered_in_sub_noise']}` "
        "in-sub support/noise posts",
        f"- **Jev model(s):** `{', '.join(m['jev_models'])}`",
        f"- **Post-level Pearson r(Qwen3, Jev):** `{m['post_level_pearson_r']:+.3f}`"
        if m.get("post_level_pearson_r") is not None
        else "- **Post-level Pearson r:** unavailable",
        "",
        "## 2. Backdoor-Adjusted Newey-West HAC Regressions (Collider F&G Excluded)",
        "| Freq | Feature | Outcome | N | Naive β (1σ %) | Adj β (1σ %) | HAC t | HAC p | FDR q |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in study["backdoor_hac"]:
        if "error" in r:
            lines.append(
                f"| {r['freq']} | `{r['feature']}` | `{r['outcome']}` | {r['n']} "
                "| — | — | — | — | — |"
            )
        else:
            lines.append(
                f"| {r['freq']} | `{r['feature']}` | `{r['outcome']}` | {r['n']} | "
                f"{r['naive_beta_1sd_pct']:+.3f} | {r['adj_beta_1sd_pct']:+.3f} | "
                f"{r['adj_t']:+.2f} | {r['adj_p']:.4f} | {r['fdr_q']:.4f} |"
            )

    lines += [
        "",
        "## 3. Bidirectional Granger Causality (Min FDR q Across Lags)",
        "| Series | N | Sentiment → Price (best lag, q) | Price → Sentiment (best lag, q) |",
        "|---|---:|---|---|",
    ]
    for name, g in study["granger"].items():
        if "error" in g:
            lines.append(f"| `{name}` | — | {g['error']} | — |")
            continue
        best_sp = min(g["sent_to_price"].items(), key=lambda kv: kv[1]["fdr_q"])
        best_ps = min(g["price_to_sent"].items(), key=lambda kv: kv[1]["fdr_q"])
        sp_str = f"lag {best_sp[0]} (p={best_sp[1]['pvalue']:.4f}, q={best_sp[1]['fdr_q']:.4f})"
        ps_str = f"lag {best_ps[0]} (p={best_ps[1]['pvalue']:.4f}, q={best_ps[1]['fdr_q']:.4f})"
        lines.append(f"| `{name}` | {g['n_obs']} | {sp_str} | {ps_str} |")

    lines += [
        "",
        "## 4. Tail Contrarian Spreads (Bottom 20% Fear minus Top 20% Greed)",
        "| Pair | Fear Mean % | Greed Mean % | Contrarian Spread % | 95% Bootstrap CI | Sig? |",
        "|---|---:|---:|---:|---|---|",
    ]
    for k, t in study["tail_contrarian"].items():
        if "error" in t:
            lines.append(f"| `{k}` | — | — | {t['error']} | — | — |")
        else:
            ci_lo, ci_hi = t["ci_95"]
            lines.append(
                f"| `{k}` | {t['lo_mean_ret_pct']:+.2f}% | {t['hi_mean_ret_pct']:+.2f}% | "
                f"{t['contrarian_spread_pct']:+.2f}% | [{ci_lo:+.2f}%, {ci_hi:+.2f}%] | "
                f"{'Yes' if t['significant_95'] else 'No'} |"
            )

    lines += [
        "",
        "## 5. Chronological 70/30 Walk-Forward Out-of-Sample Check",
        "| Pair | Train IC | Direction | Test IC | Test p | Hit Rate | Net Sharpe (10 bps) |",
        "|---|---:|---|---:|---:|---:|---:|",
    ]
    for k, o in study["walkforward_oos"].items():
        if "error" in o:
            lines.append(f"| `{k}` | — | — | {o['error']} | — | — | — |")
        else:
            lines.append(
                f"| `{k}` | {o['train_ic']:+.3f} | {o['inferred_direction']} | "
                f"{o['test_ic']:+.3f} | {o['test_ic_p']:.4f} | "
                f"{o['test_hit_rate']:.1%} | {o['test_net_sharpe_ann']:+.2f} |"
            )

    cal = study["jev_panic_calibration"]
    lines += [
        "",
        "## 6. Empirical `_PANIC_PROFILE_JEV` Band Calibration",
        f"- **Evaluated days:** `{cal.get('days', 0)}`",
    ]
    if cal.get("days", 0) > 0:
        lines += [
            f"- **Distribution:** min=`{cal['min']}`, p25=`{cal['p25']}`, p50=`{cal['p50']}`, "
            f"p75=`{cal['p75']}`, max=`{cal['max']}`",
            f"- **Bands:** `{cal['bands']}`",
            f"- **Top 5 Panic days:** `{cal['top_5_panic_days']}`",
            f"- **Calmest 5 days:** `{cal['calmest_5_days']}`",
        ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run paired Qwen3 vs Jev causal study.")
    parser.add_argument("--db", required=True, help="Path to SQLite DB with jev_shadow_scores")
    parser.add_argument("--table", default="jev_shadow_scores", help="Shadow table name")
    parser.add_argument("--start", default="2026-07-26", help="Start date (YYYY-MM-DD)")
    parser.add_argument("--out-md", default=None, help="Optional markdown report output path")
    parser.add_argument("--out-json", default=None, help="Optional JSON summary output path")
    args = parser.parse_args()

    study = run_study(args.db, shadow_table=args.table, start_date=args.start)
    md = render_markdown(study)
    print(md)
    if args.out_md:
        Path(args.out_md).write_text(md)
    if args.out_json:
        Path(args.out_json).write_text(json.dumps(study, indent=2))


if __name__ == "__main__":
    main()
