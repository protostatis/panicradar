"""Data loading, split definitions, and causal price-only features.

Conventions (verified against fast_replay.py / build_replay_dashboard.py):
- Daily OHLC rows for BTC-USD and ETH-USD are sliced into 7-row windows; slice e
  ends on replay frame date dates[e].
- W[e] = prod(close/open over the 7 daily rows of slice e) - 1, for BTC/ETH/USD.
- Weights chosen at frame e apply to the NEXT week W[e+1].
- Main replay frames are 2016-05-26 .. 2026-12-17 (552 weekly frames).
- Split by frame date (inclusive):
    train: 2016-05-26 .. 2021-12-31  (frames 0..292, last 2021-12-30)
    val:   2022-01-01 .. 2023-12-31  (frames 293..396, first 2022-01-06)
    test:  2024-01-01 .. 2026-12-17  (frames 397..551, first 2024-01-04)

All features at frame e use only data up to and including slice e (through the
frame date).  Feature standardization is fit on TRAIN rows only and frozen for
validation/test.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

PPO_DIR = Path(__file__).resolve().parent
REPLAY_DIR = PPO_DIR.parent
DATASETS_DIR = REPLAY_DIR / "datasets"
OUT_DIR = REPLAY_DIR / "out"

ASSETS = ["BTC", "ETH", "USD"]
ASSET_COLS = {"BTC": 0, "ETH": 1, "USD": 2}
PERIOD = 7
N_ASSETS = 3

SPLIT_DATES = {
    "train": ("2016-05-26", "2021-12-31"),
    "val": ("2022-01-01", "2023-12-31"),
    "test": ("2024-01-01", "2026-12-17"),
}

# First frame with a complete 52-week lookback (index 51 has 52 weekly returns);
# episode starts use >= WARMUP_IDX for margin.
WARMUP_IDX = 53

# Default starting allocation (matches CPM initial 600/300/100) used for the
# previous-weight feature and initial rebalance at the start of an eval window.
INIT_WEIGHTS = np.array([0.6, 0.3, 0.1], dtype=np.float64)


@dataclass
class ReplayData:
    dates: pd.DatetimeIndex
    date_strs: List[str]
    W: np.ndarray  # (N, 3) weekly slice returns; row e realized at frame e
    ret_daily: np.ndarray  # (N*7, 3) daily open->close returns
    feature_names: List[str]
    raw_features: np.ndarray  # (N, F) unstandardized causal features
    X: np.ndarray  # (N, F) standardized with train-only scaler, clipped
    scaler_mean: np.ndarray
    scaler_std: np.ndarray
    splits: Dict[str, Tuple[int, int]]  # inclusive frame index ranges
    n: int
    warmup_idx: int

    def feature_index(self, name: str) -> int:
        return self.feature_names.index(name)

    def col(self, name: str) -> np.ndarray:
        return self.raw_features[:, self.feature_index(name)]


def _nan_rolling_apply(arr: np.ndarray, k: int, fn) -> np.ndarray:
    """Apply fn to trailing window arr[e-k+1:e+1]; NaN if fewer than k rows."""
    n, d = arr.shape
    out = np.full((n, d), np.nan, dtype=np.float64)
    for e in range(k - 1, n):
        out[e] = fn(arr[e - k + 1 : e + 1], axis=0)
    return out


def _rolling_prod_returns(c: np.ndarray, k: int) -> np.ndarray:
    """Cumulative return over the trailing k weekly returns ending at e."""
    n, d = c.shape
    out = np.full((n, d), np.nan, dtype=np.float64)
    for e in range(k - 1, n):
        out[e] = np.prod(1.0 + c[e - k + 1 : e + 1], axis=0) - 1.0
    return out


def _rolling_corr(a: np.ndarray, b: np.ndarray, k: int) -> np.ndarray:
    n = len(a)
    out = np.full(n, np.nan, dtype=np.float64)
    for e in range(k - 1, n):
        x = a[e - k + 1 : e + 1]
        y = b[e - k + 1 : e + 1]
        if np.std(x) > 1e-12 and np.std(y) > 1e-12:
            out[e] = float(np.corrcoef(x, y)[0, 1])
    return out


def load_replay_data(verbose: bool = False) -> ReplayData:
    td = pd.read_parquet(DATASETS_DIR / "ticker_daily_extended.pqt")
    eth = td[td.ticker == "ETH-USD"].copy()
    btc = td[td.ticker == "BTC-USD"].copy().reindex(eth.index)
    if btc[["open", "close", "high", "low"]].isna().any().any():
        raise ValueError("BTC-USD alignment with ETH-USD index has NaNs")

    ret_daily = np.column_stack(
        [
            btc["close"].values / btc["open"].values,
            eth["close"].values / eth["open"].values,
            np.ones(len(eth)),
        ]
    ).astype(np.float64)
    hl_daily = np.column_stack(
        [
            (btc["high"].values - btc["low"].values) / btc["open"].values,
            (eth["high"].values - eth["low"].values) / eth["open"].values,
        ]
    ).astype(np.float64)

    R = pd.read_parquet(DATASETS_DIR / "replay_today_ratio.pqt")
    dates = pd.DatetimeIndex(R.index)
    n = len(dates)
    if len(ret_daily) != n * PERIOD:
        raise ValueError(f"daily rows {len(ret_daily)} != {n}*7")

    # Slice end dates must match replay frame dates exactly.
    end_dates = eth.index[np.arange(n) * PERIOD + PERIOD - 1]
    if not (end_dates == dates).all():
        raise ValueError("weekly slice end dates do not match replay_today_ratio index")

    W = np.array(
        [np.cumprod(ret_daily[e * PERIOD : (e + 1) * PERIOD], axis=0)[-1] - 1.0 for e in range(n)],
        dtype=np.float64,
    )
    date_strs = [d.strftime("%Y-%m-%d") for d in dates]

    # Split index ranges (inclusive) by frame date.
    splits: Dict[str, Tuple[int, int]] = {}
    for name, (a, b) in SPLIT_DATES.items():
        idx = [i for i, d in enumerate(date_strs) if a <= d <= b]
        if not idx:
            raise ValueError(f"empty split {name}")
        splits[name] = (idx[0], idx[-1])

    # ---- causal price-only features ----
    c = W[:, :2]  # BTC, ETH weekly returns
    dr = ret_daily[:, :2].reshape(n, PERIOD, 2)  # slice e -> 7 daily returns
    hl = hl_daily.reshape(n, PERIOD, 2)

    # Weekly price index P[e] = prod_{0..e}(1+c); for rolling windows use arr.
    P = np.cumprod(1.0 + c, axis=0)

    feats: List[np.ndarray] = []
    names: List[str] = []

    def add(name: str, arr: np.ndarray) -> None:
        arr = np.asarray(arr, dtype=np.float64)
        if arr.ndim == 1:
            arr = arr[:, None]
        if arr.shape[0] != n:
            raise ValueError(f"feature {name} has wrong length {arr.shape}")
        feats.append(arr)
        names.extend([name] if arr.shape[1] == 1 else [f"{name}_{ASSETS[j]}" for j in range(arr.shape[1])])

    # 1-week return (current completed week).
    add("w1", c)
    # Multi-horizon momentum.
    for k in (4, 13, 26, 52):
        add(f"mom{k}", _rolling_prod_returns(c, k))
    # Realized weekly vol (annualized, sqrt(52)).
    for k in (4, 13, 52):
        v = _nan_rolling_apply(c, k, lambda x, axis: np.std(x, axis=axis, ddof=1) * np.sqrt(52.0))
        add(f"vol{k}", v)
    # Vol term structure ratio.
    v13 = _nan_rolling_apply(c, 13, lambda x, axis: np.std(x, axis=axis, ddof=1) * np.sqrt(52.0))
    v52 = _nan_rolling_apply(c, 52, lambda x, axis: np.std(x, axis=axis, ddof=1) * np.sqrt(52.0))
    add("volratio_13_52", v13 / np.maximum(v52, 1e-8))

    # Drawdown from trailing 52-week high and distance from 52-week mean.
    roll_max = _nan_rolling_apply(P, 52, lambda x, axis: np.max(x, axis=axis))
    roll_mean = _nan_rolling_apply(P, 52, lambda x, axis: np.mean(x, axis=axis))
    add("dd52", P / roll_max - 1.0)
    add("ma_dist52", P / roll_mean - 1.0)

    # Daily realized vol over last 28 and 91 calendar-ish daily rows (trailing weeks).
    flat_daily = dr.reshape(n * PERIOD, 2)
    dvol28 = np.full((n, 2), np.nan)
    dvol91 = np.full((n, 2), np.nan)
    for e in range(n):
        if e >= 3:
            x = flat_daily[(e - 3) * PERIOD : (e + 1) * PERIOD]
            dvol28[e] = np.std(x, axis=0, ddof=1) * np.sqrt(365.0)
        if e >= 12:
            x = flat_daily[(e - 12) * PERIOD : (e + 1) * PERIOD]
            dvol91[e] = np.std(x, axis=0, ddof=1) * np.sqrt(365.0)
    add("dvol28", dvol28)
    add("dvol91", dvol91)

    # Mean intraweek daily high-low range over trailing 4 weeks.
    hl4 = np.full((n, 2), np.nan)
    for e in range(3, n):
        hl4[e] = hl[e - 3 : e + 1].reshape(-1, 2).mean(axis=0)
    add("hl_range4", hl4)

    # Fraction of negative weekly returns over trailing 13 weeks.
    neg13 = _nan_rolling_apply(c, 13, lambda x, axis: (x < 0).mean(axis=axis))
    add("neg_frac13", neg13)

    # BTC/ETH cross-asset and regime features.
    add("rel_mom4", _rolling_prod_returns(c, 4)[:, 0] - _rolling_prod_returns(c, 4)[:, 1])
    m13 = _rolling_prod_returns(c, 13)
    add("rel_mom13", m13[:, 0] - m13[:, 1])
    logr = np.log(np.maximum(P[:, 0], 1e-8) / np.maximum(P[:, 1], 1e-8))
    lr_mean = np.full(n, np.nan)
    lr_std = np.full(n, np.nan)
    for e in range(51, n):
        w = logr[e - 51 : e + 1]
        lr_mean[e] = w.mean()
        lr_std[e] = w.std(ddof=1)
    add("log_ratio_z52", (logr - lr_mean) / np.maximum(lr_std, 1e-8))
    lr_chg4 = np.full(n, np.nan)
    lr_chg4[4:] = logr[4:] - logr[:-4]
    add("log_ratio_chg4", lr_chg4)
    add("corr13", _rolling_corr(c[:, 0], c[:, 1], 13))
    add("corr52", _rolling_corr(c[:, 0], c[:, 1], 52))
    add("avg_vol_ratio", np.mean(v13 / np.maximum(v52, 1e-8), axis=1))
    add("spread1", c[:, 0] - c[:, 1])
    add("avg_vol13", np.mean(v13, axis=1))

    raw = np.concatenate(feats, axis=1)
    feature_names = names
    if raw.shape[1] != len(feature_names):
        raise ValueError("feature name mismatch")

    # Train-only scaler.  Fit on train frames from warmup onwards where finite.
    tr0, tr1 = splits["train"]
    fit_rows = raw[max(tr0, WARMUP_IDX) : tr1 + 1]
    if not np.isfinite(fit_rows).all():
        bad = [feature_names[j] for j in range(len(feature_names)) if not np.isfinite(fit_rows[:, j]).all()]
        raise ValueError(f"non-finite training features: {bad}")
    mean = fit_rows.mean(axis=0)
    std = fit_rows.std(axis=0, ddof=0)
    std = np.where(std < 1e-8, 1.0, std)
    X = (raw - mean) / std
    X = np.nan_to_num(X, nan=0.0, posinf=5.0, neginf=-5.0)
    X = np.clip(X, -5.0, 5.0)
    X[:WARMUP_IDX] = np.clip(X[:WARMUP_IDX], -5.0, 5.0)  # early NaNs already 0

    data = ReplayData(
        dates=dates,
        date_strs=date_strs,
        W=W,
        ret_daily=ret_daily,
        feature_names=feature_names,
        raw_features=raw,
        X=X.astype(np.float32),
        scaler_mean=mean,
        scaler_std=std,
        splits=splits,
        n=n,
        warmup_idx=WARMUP_IDX,
    )
    if verbose:
        print(
            f"loaded replay data: frames={n} {date_strs[0]}..{date_strs[-1]} "
            f"features={len(feature_names)} splits={ {k: (data.date_strs[v[0]], data.date_strs[v[1]], v[1]-v[0]+1) for k, v in splits.items()} }"
        )
    return data


if __name__ == "__main__":
    d = load_replay_data(verbose=True)
    print("feature names:", len(d.feature_names))
    for i, nm in enumerate(d.feature_names):
        print(f"  {i:2d} {nm:20s} mean={d.scaler_mean[i]: .5f} std={d.scaler_std[i]: .5f}")
    for s in ("train", "val", "test"):
        a, b = d.splits[s]
        print(s, a, b, d.date_strs[a], d.date_strs[b], "X finite", bool(np.isfinite(d.X[a:b+1]).all()))
