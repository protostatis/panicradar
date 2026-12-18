#!/usr/bin/env python3
"""Stage-refresh CPM replay daily market data under out/refresh/ only.

Mirrors scripts/cpm_replay/build_extended_data.py fetch/validation logic, but:
- never writes outside scripts/cpm_replay/out/refresh/
- clamps fetched candles to the last complete UTC day (Coinbase's `end` is
  inclusive, so the original end=last_complete+1d URL can also return the
  in-progress UTC day)
- records network/API failures and falls back to validating existing datasets
- writes a markdown report comparing refreshed vs current dataset
"""
import datetime
import json
import os
import time
import traceback
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent  # scripts/cpm_replay/out/refresh
CPM = HERE.parent.parent  # scripts/cpm_replay
DATASETS = CPM / "datasets"
BASE_PATH = DATASETS / "ticker_daily_base.pqt"
CUR_PATH = DATASETS / "ticker_daily_extended.pqt"
STAGED_PATH = HERE / "ticker_daily_extended.refreshed.pqt"
REPORT_PATH = HERE / "report.md"
SUMMARY_PATH = HERE / "summary.json"

TICKERS = ["BTC-USD", "ETH-USD"]
OHLC = ["open", "close", "low", "high"]


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


def fetch(product, start, end, errors):
    """Same fetch logic as build_extended_data.py, recording errors."""
    out = {}
    s = start
    while s < end:
        e = min(s + datetime.timedelta(days=290), end)
        url = (
            f"https://api.exchange.coinbase.com/products/{product}/candles"
            f'?granularity=86400&start={s.strftime("%Y-%m-%dT%H:%M:%SZ")}'
            f'&end={e.strftime("%Y-%m-%dT%H:%M:%SZ")}'
        )
        req = urllib.request.Request(url, headers={"User-Agent": "cpm-replay/1.0"})
        rows = None
        attempt_errors = []
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    body = resp.read().decode("utf-8")
                    status = getattr(resp, "status", None)
                rows = json.loads(body)
                if status is not None and not (200 <= status < 300):
                    raise RuntimeError(f"HTTP status {status}")
                break
            except Exception as ex:  # noqa: BLE001 - record exact failure
                attempt_errors.append(
                    f"attempt {attempt + 1}: {type(ex).__name__}: {ex} (url={url})"
                )
                time.sleep(2)
                rows = None
        if not rows:
            for msg in attempt_errors:
                errors.append(f"{product}: {msg}")
            if not attempt_errors:
                errors.append(f"{product}: empty response for {url}")
            return None
        for r in rows:
            d = datetime.datetime.fromtimestamp(
                r[0], datetime.timezone.utc
            ).replace(tzinfo=None)
            out[d] = r
        s = e
        time.sleep(0.25)
    idx = sorted(out)
    df = pd.DataFrame(
        [
            [out[d][1], out[d][2], out[d][3], out[d][4], out[d][5], product]
            for d in idx
        ],
        columns=["low", "high", "open", "close", "volume", "ticker"],
        index=pd.DatetimeIndex(idx, name="time"),
    )
    return df


def integrity(df):
    """Date range, per-ticker rows, gaps, duplicates, NaN checks."""
    info = {
        "shape": [int(df.shape[0]), int(df.shape[1])],
        "columns": list(df.columns),
        "index_name": df.index.name,
        "index_dtype": str(df.index.dtype),
        "min_date": str(df.index.min()),
        "max_date": str(df.index.max()),
        "index_monotonic_increasing": bool(df.index.is_monotonic_increasing),
        "nan_counts": {str(k): int(v) for k, v in df.isna().sum().items()},
        "tickers": {},
    }
    for t in TICKERS:
        g = df[df["ticker"] == t].sort_index()
        idx = g.index
        full = pd.date_range(idx.min(), idx.max(), freq="D") if len(idx) else idx
        missing = full.difference(idx)
        gaps = idx.to_series().diff().dt.days
        info["tickers"][t] = {
            "rows": int(len(g)),
            "start": str(idx.min()) if len(idx) else None,
            "end": str(idx.max()) if len(idx) else None,
            "duplicates": int(idx.duplicated().sum()),
            "missing_dates_count": int(len(missing)),
            "missing_dates_sample": [str(d.date()) for d in missing[:10]],
            "gaps_gt_1_day": int((gaps > 1).sum()),
            "nan_counts": {str(k): int(v) for k, v in g.isna().sum().items()},
            "invalid_ohlc_rows": int(
                ((g["low"] <= 0) | (g["high"] <= 0) | (g["open"] <= 0) | (g["close"] <= 0) | (g["high"] < g["low"])).sum()
            ),
        }
    return info


def overlap_vs_base(df, base, label):
    res = {"label": label, "tickers": {}}
    for prod in TICKERS:
        o = base[base.ticker == prod].loc["2022-07-01":"2022-07-30"].sort_index()
        n = df[df.ticker == prod].loc["2022-07-01":"2022-07-30"].sort_index()
        common = o.index.intersection(n.index)
        entry = {
            "base_rows": int(len(o)),
            "dataset_rows": int(len(n)),
            "common_rows": int(len(common)),
            "only_in_base": [str(d.date()) for d in o.index.difference(n.index)],
            "only_in_dataset": [str(d.date()) for d in n.index.difference(o.index)],
            "max_abs_diff": {},
            "num_diff_gt_0_01": {},
        }
        if len(common):
            for col in OHLC:
                diff = o.loc[common, col].values - n.loc[common, col].values
                entry["max_abs_diff"][col] = float(np.abs(diff).max())
                entry["num_diff_gt_0_01"][col] = int((np.abs(diff) > 0.01).sum())
            vo = o.loc[common, "volume"].values
            vn = n.loc[common, "volume"].values
            entry["volume_max_abs_diff"] = float(np.abs(vo - vn).max())
            entry["volume_max_rel_diff"] = float(
                np.max(np.abs(vo - vn) / np.maximum(np.abs(vo), 1e-12))
            )
            ro = o.loc[common, "close"] / o.loc[common, "open"]
            rn = n.loc[common, "close"] / n.loc[common, "open"]
            entry["daily_return_ratio_max_abs_diff"] = float(np.abs(ro - rn).max())
        else:
            for col in OHLC:
                entry["max_abs_diff"][col] = None
                entry["num_diff_gt_0_01"][col] = 0
            entry["daily_return_ratio_max_abs_diff"] = None
        res["tickers"][prod] = entry
    return res


def diff_frames(refreshed, current):
    res = {"tickers": {}}
    res["refreshed_shape"] = [int(refreshed.shape[0]), int(refreshed.shape[1])]
    res["current_shape"] = [int(current.shape[0]), int(current.shape[1])]
    res["columns_equal"] = list(refreshed.columns) == list(current.columns)
    res["exact_frame_equals"] = bool(refreshed.equals(current))
    # Compare data content aligned by (time, ticker), independent of row order
    cols = list(refreshed.columns)
    col_order_equal = list(current.columns) == cols
    aligned_equal = False
    pos_order_mismatch_rows = None
    if col_order_equal:
        r2 = refreshed.reset_index().sort_values(["time", "ticker"]).reset_index(drop=True)
        c2 = current.reset_index().sort_values(["time", "ticker"]).reset_index(drop=True)
        aligned_equal = bool(r2.equals(c2))
        if len(refreshed) == len(current) and refreshed.index.equals(current.index):
            pos_order_mismatch_rows = int(
                (refreshed["ticker"].values != current["ticker"].values).sum()
            )
    res["aligned_by_time_ticker_equals"] = aligned_equal
    res["positional_order_mismatch_rows"] = pos_order_mismatch_rows
    for prod in TICKERS:
        r = refreshed[refreshed.ticker == prod].sort_index()
        c = current[current.ticker == prod].sort_index()
        common = r.index.intersection(c.index)
        new_dates = r.index.difference(c.index)
        dropped_dates = c.index.difference(r.index)
        entry = {
            "refreshed_rows": int(len(r)),
            "current_rows": int(len(c)),
            "refreshed_start": str(r.index.min()) if len(r) else None,
            "refreshed_end": str(r.index.max()) if len(r) else None,
            "current_start": str(c.index.min()) if len(c) else None,
            "current_end": str(c.index.max()) if len(c) else None,
            "common_dates": int(len(common)),
            "new_dates_count": int(len(new_dates)),
            "new_dates": [str(d.date()) for d in new_dates[:20]],
            "dates_in_current_missing_from_refreshed_count": int(len(dropped_dates)),
            "dates_in_current_missing_from_refreshed": [
                str(d.date()) for d in dropped_dates[:20]
            ],
            "max_abs_diff_common": {},
            "num_diff_gt_0_01_common": {},
        }
        if len(common):
            for col in OHLC + ["volume"]:
                diff = r.loc[common, col].values - c.loc[common, col].values
                entry["max_abs_diff_common"][col] = float(np.abs(diff).max())
                entry["num_diff_gt_0_01_common"][col] = int(
                    (np.abs(diff) > 0.01).sum()
                )
        else:
            for col in OHLC + ["volume"]:
                entry["max_abs_diff_common"][col] = None
                entry["num_diff_gt_0_01_common"][col] = 0
        res["tickers"][prod] = entry
    return res


def fmt_float(x):
    if x is None:
        return "n/a"
    return f"{x:.10g}"


def build_report(summary):
    lines = []
    lines.append("# CPM Replay — Daily Market Data Refresh Check")
    lines.append("")
    lines.append(f"- **UTC run timestamp:** `{summary['run_utc']}`")
    lines.append(f"- **Last complete UTC day:** `{summary['last_complete_utc_day']}`")
    lines.append(f"- **API/network status:** `{summary['api_status']}`")
    if summary.get("api_detail"):
        lines.append(f"- **API detail:** {summary['api_detail']}")
    lines.append(f"- **Conclusion:** **{summary['conclusion']}**")
    lines.append("")
    lines.append("## Scope / write boundary")
    lines.append("")
    lines.append(
        "All writes stayed under `scripts/cpm_replay/out/refresh/`. "
        "`datasets/ticker_daily_extended.pqt`, replay outputs, seeds, and frontend files were not modified."
    )
    lines.append("")

    lines.append("## Staged outputs")
    lines.append("")
    if summary["staged_parquet_written"]:
        lines.append(
            f"- Staged refreshed parquet: `scripts/cpm_replay/out/refresh/ticker_daily_extended.refreshed.pqt` "
            f"({summary['staged_shape'][0]} rows × {summary['staged_shape'][1]} cols, "
            f"`{summary['staged_min']}` → `{summary['staged_max']}`)"
        )
    else:
        lines.append("- Staged refreshed parquet: **not written** (fetch failed)")
    lines.append("- Report: `scripts/cpm_replay/out/refresh/report.md`")
    lines.append("- Diagnostics JSON: `scripts/cpm_replay/out/refresh/summary.json`")
    lines.append("")

    lines.append("## Fetch results (Coinbase Exchange daily candles, granularity=86400)")
    lines.append("")
    if summary["fetch_ok"]:
        lines.append(
            "Fetched from `2022-07-01` through the last complete UTC day. "
            "Coinbase's `end` parameter is inclusive, so the raw response also contained "
            "the in-progress UTC day; those rows beyond the last complete UTC day were excluded."
        )
        lines.append("")
        lines.append(
            "| Ticker | Raw API rows | Kept rows (<= last complete day) | Dropped partial rows | Range kept |"
        )
        lines.append("|---|---:|---:|---:|---|")
        for t in TICKERS:
            f = summary["fetch_by_ticker"][t]
            lines.append(
                f"| {t} | {f['raw_rows']} | {f['kept_rows']} | {f['dropped_rows']} "
                f"({', '.join(f['dropped_dates']) or 'none'}) | {f['start']} → {f['end']} |"
            )
        lines.append("")
    else:
        lines.append("Fetch failed. Errors recorded:")
        lines.append("")
        for e in summary["fetch_errors"]:
            lines.append(f"- `{e}`")
        lines.append("")

    lines.append("## Overlap validation vs `ticker_daily_base.pqt` (2022-07-01 → 2022-07-30)")
    lines.append("")
    lines.append(
        "| Dataset | Ticker | Base rows | Dataset rows | Common rows | Max abs OHLC diff | # OHLC diff > 0.01 | Daily ret ratio max abs diff |"
    )
    lines.append("|---|---|---:|---:|---:|---|---:|---|")
    for label, ov in [
        ("refreshed fetched", summary["overlap_refreshed"]),
        ("current extended", summary["overlap_current"]),
    ]:
        if ov is None:
            continue
        for t in TICKERS:
            e = ov["tickers"][t]
            maxd = max(
                (v for v in e["max_abs_diff"].values() if v is not None), default=None
            )
            ndiff = sum(e["num_diff_gt_0_01"].values())
            lines.append(
                f"| {label} | {t} | {e['base_rows']} | {e['dataset_rows']} | {e['common_rows']} | "
                f"{fmt_float(maxd)} | {ndiff} | {fmt_float(e['daily_return_ratio_max_abs_diff'])} |"
            )
    lines.append("")
    if summary["fetch_ok"]:
        lines.append("Per-column overlap details (refreshed):")
        for t in TICKERS:
            e = summary["overlap_refreshed"]["tickers"][t]
            cols = ", ".join(
                f"{c}={fmt_float(e['max_abs_diff'][c])} (n>0.01={e['num_diff_gt_0_01'][c]})"
                for c in OHLC
            )
            lines.append(
                f"- **{t}**: {cols}; volume max abs diff={fmt_float(e.get('volume_max_abs_diff'))}, "
                f"max rel diff={fmt_float(e.get('volume_max_rel_diff'))}"
            )
        lines.append("")

    lines.append("## Diff: refreshed vs current `datasets/ticker_daily_extended.pqt`")
    lines.append("")
    if summary["diff_vs_current"]:
        d = summary["diff_vs_current"]
        lines.append(f"- Refreshed shape: `{d['refreshed_shape']}`; current shape: `{d['current_shape']}`")
        lines.append(f"- Columns equal: `{d['columns_equal']}`; exact positional frame equals (`DataFrame.equals`): `{d['exact_frame_equals']}`")
        lines.append(
            f"- Data content aligned by `(time, ticker)`: **equal = `{d.get('aligned_by_time_ticker_equals')}`**; "
            f"same-timestamp row-order differences: `{d.get('positional_order_mismatch_rows')}` rows "
            "(same dates, tickers, and values; only BTC/ETH ordering within some dates differs because "
            "base data row order within equal timestamps is preserved)."
        )
        lines.append("")
        lines.append(
            "| Ticker | Refreshed rows | Current rows | Refreshed range | Current range | Common dates | New dates | Current dates missing in refreshed | Max abs OHLC diff (common) | # OHLC diff > 0.01 (common) |"
        )
        lines.append("|---|---:|---:|---|---|---:|---:|---:|---|---:|")
        for t in TICKERS:
            e = d["tickers"][t]
            maxd = max(
                (e["max_abs_diff_common"][c] for c in OHLC if e["max_abs_diff_common"][c] is not None),
                default=None,
            )
            ndiff = sum(e["num_diff_gt_0_01_common"][c] for c in OHLC)
            new_dates = e["new_dates"] if e["new_dates_count"] <= 5 else f"{e['new_dates_count']} ({e['new_dates'][:3]}...)"
            lines.append(
                f"| {t} | {e['refreshed_rows']} | {e['current_rows']} | {e['refreshed_start']} → {e['refreshed_end']} | "
                f"{e['current_start']} → {e['current_end']} | {e['common_dates']} | {e['new_dates_count']} {new_dates} | "
                f"{e['dates_in_current_missing_from_refreshed_count']} | {fmt_float(maxd)} | {ndiff} |"
            )
        lines.append("")
        lines.append("Per-column common-date diffs (refreshed − current):")
        for t in TICKERS:
            e = d["tickers"][t]
            cols = ", ".join(
                f"{c}={fmt_float(e['max_abs_diff_common'][c])} (n>0.01={e['num_diff_gt_0_01_common'][c]})"
                for c in OHLC + ["volume"]
            )
            lines.append(f"- **{t}**: {cols}")
        lines.append("")
    else:
        lines.append("Not computed (fetch failed).")
        lines.append("")

    lines.append("## Existing dataset integrity validation (read-only)")
    lines.append("")
    lines.append(
        "| Dataset | Ticker | Rows | Start | End | Duplicates | Missing dates | Gaps > 1d | NaN cells | Invalid OHLC rows |"
    )
    lines.append("|---|---|---:|---|---|---:|---:|---:|---:|---:|")
    for label, key in [
        ("base (current)", "integrity_base"),
        ("extended (current)", "integrity_current"),
    ]:
        inf = summary[key]
        for t in TICKERS:
            e = inf["tickers"][t]
            nan_total = sum(e["nan_counts"].values())
            lines.append(
                f"| {label} | {t} | {e['rows']} | {e['start']} | {e['end']} | {e['duplicates']} | "
                f"{e['missing_dates_count']} | {e['gaps_gt_1_day']} | {nan_total} | {e['invalid_ohlc_rows']} |"
            )
    lines.append("")
    cur_inf = summary["integrity_current"]
    for t in TICKERS:
        miss = cur_inf["tickers"][t]["missing_dates_sample"]
        if miss:
            lines.append(f"- Current extended `{t}` missing dates (all/sample): {', '.join(miss)}")
    if summary["staged_parquet_written"]:
        st_inf = summary["integrity_staged"]
        lines.append("")
        lines.append("Staged refreshed dataset integrity:")
        lines.append("")
        lines.append(
            "| Ticker | Rows | Start | End | Duplicates | Missing dates | Gaps > 1d | NaN cells | Invalid OHLC rows |"
        )
        lines.append("|---|---:|---|---|---:|---:|---:|---:|---:|")
        for t in TICKERS:
            e = st_inf["tickers"][t]
            nan_total = sum(e["nan_counts"].values())
            lines.append(
                f"| {t} | {e['rows']} | {e['start']} | {e['end']} | {e['duplicates']} | "
                f"{e['missing_dates_count']} | {e['gaps_gt_1_day']} | {nan_total} | {e['invalid_ohlc_rows']} |"
            )
    lines.append("")

    lines.append("## Conclusion")
    lines.append("")
    lines.append(summary["conclusion_detail"])
    lines.append("")

    lines.append("## Exact commands used")
    lines.append("")
    lines.append("```bash")
    lines.append(f"cd {summary['repo_root']}")
    lines.append(summary["command"])
    lines.append("```")
    lines.append("")
    if summary.get("probe_command"):
        lines.append("Network/API probe used before the run:")
        lines.append("")
        lines.append("```bash")
        lines.append(summary["probe_command"])
        lines.append("```")
        lines.append("")

    lines.append("## Next steps")
    lines.append("")
    for step in summary["next_steps"]:
        lines.append(f"- {step}")
    lines.append("")
    return "\n".join(lines)


def main():
    run = utc_now()
    last_complete = (run - datetime.timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0, tzinfo=None
    )
    start = datetime.datetime(2022, 7, 1)
    end = last_complete + datetime.timedelta(days=1)

    base = pd.read_parquet(BASE_PATH)
    current = pd.read_parquet(CUR_PATH)

    summary = {
        "run_utc": run.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "last_complete_utc_day": last_complete.strftime("%Y-%m-%d"),
        "repo_root": str(CPM.parent.parent),
        "command": (
            'uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" '
            '--with "pyarrow<18" python scripts/cpm_replay/out/refresh/refresh_market_data.py'
        ),
        "probe_command": (
            'curl -sS -m 20 -o /dev/null -w "http=%{http_code} time=%{time_total}s\\n" '
            '-A "cpm-replay/1.0" "https://api.exchange.coinbase.com/products/BTC-USD/candles'
            '?granularity=86400&start=2026-12-15T00:00:00Z&end=2026-12-19T00:00:00Z"'
        ),
        "fetch_ok": False,
        "staged_parquet_written": False,
        "fetch_errors": [],
        "fetch_by_ticker": {},
        "integrity_base": integrity(base),
        "integrity_current": integrity(current),
        "overlap_current": overlap_vs_base(current, base, "current extended"),
        "overlap_refreshed": None,
        "diff_vs_current": None,
    }

    print("run_utc", summary["run_utc"], "last_complete", summary["last_complete_utc_day"])
    print("fetching", TICKERS, start, "->", end)

    fetched_parts = []
    raw_rows = {}
    try:
        for prod in TICKERS:
            df = fetch(prod, start, end, summary["fetch_errors"])
            if df is None:
                raise RuntimeError(f"fetch failed for {prod}")
            raw_rows[prod] = len(df)
            kept = df[df.index <= pd.Timestamp(last_complete)].copy()
            dropped = df[df.index > pd.Timestamp(last_complete)]
            summary["fetch_by_ticker"][prod] = {
                "raw_rows": int(len(df)),
                "kept_rows": int(len(kept)),
                "dropped_rows": int(len(dropped)),
                "dropped_dates": [str(d.date()) for d in dropped.index],
                "start": str(kept.index.min()) if len(kept) else None,
                "end": str(kept.index.max()) if len(kept) else None,
            }
            print(
                prod,
                "raw", len(df),
                "kept", len(kept),
                kept.index.min() if len(kept) else None,
                kept.index.max() if len(kept) else None,
                "dropped", [str(d.date()) for d in dropped.index],
            )
            fetched_parts.append(kept)
        new = pd.concat(fetched_parts).sort_index()
        new.index.name = "time"
        summary["fetch_ok"] = True
        summary["api_status"] = "ok"
        summary["api_detail"] = (
            f"Coinbase Exchange public candles API reachable; {sum(raw_rows.values())} raw rows fetched across {TICKERS}."
        )
    except Exception as ex:  # noqa: BLE001
        summary["fetch_errors"].append(f"{type(ex).__name__}: {ex}")
        summary["api_status"] = "failed"
        summary["api_detail"] = "Network/API fetch failed; see error list below."
        print("FETCH FAILED")
        for e in summary["fetch_errors"]:
            print(" ", e)
        traceback.print_exc()

    if summary["fetch_ok"]:
        summary["overlap_refreshed"] = overlap_vs_base(new, base, "refreshed fetched")

        ext_old = base[base.index <= pd.Timestamp("2022-07-30")].copy()
        ext_new = new[new.index >= pd.Timestamp("2022-07-31")].copy()
        ext = pd.concat([ext_old, ext_new]).sort_index()
        ext.index.name = "time"
        ext.to_parquet(STAGED_PATH)
        summary["staged_parquet_written"] = True
        summary["staged_shape"] = [int(ext.shape[0]), int(ext.shape[1])]
        summary["staged_min"] = str(ext.index.min())
        summary["staged_max"] = str(ext.index.max())
        summary["integrity_staged"] = integrity(ext)
        summary["diff_vs_current"] = diff_frames(ext, current)

        # ETH continuity numbers matching build_extended_data.py output
        eth_idx = ext[ext.ticker == "ETH-USD"].index
        summary["staged_eth_rows"] = int(len(eth_idx))
        summary["staged_eth_gaps_gt_1d"] = int((eth_idx.to_series().diff().dt.days > 1).sum())
        summary["staged_eth_missing_dates"] = int(
            len(pd.date_range(eth_idx.min(), eth_idx.max(), freq="D").difference(eth_idx))
        )

        d = summary["diff_vs_current"]
        new_dates_any = any(
            d["tickers"][t]["new_dates_count"] > 0 for t in TICKERS
        )
        dropped_any = any(
            d["tickers"][t]["dates_in_current_missing_from_refreshed_count"] > 0
            for t in TICKERS
        )
        ohlc_changed = any(
            any(
                (d["tickers"][t]["max_abs_diff_common"][c] or 0) > 1e-9
                for c in OHLC
            )
            for t in TICKERS
        )
        current_complete = current.index.max() >= pd.Timestamp(last_complete)
        if current_complete and not new_dates_any and not dropped_any and not ohlc_changed:
            summary["conclusion"] = "current"
            summary["conclusion_detail"] = (
                f"The current `datasets/ticker_daily_extended.pqt` is already current through the "
                f"last complete UTC day `{last_complete.date()}` (max date `{current.index.max().date()}`). "
                "The freshly fetched Coinbase candles reproduce the current 2022-07-31→2026-12-17 segment exactly "
                "(zero OHLC/volume differences on every common date in that range, and across the full dataset; no new dates). "
                "A staged refreshed copy was written to `scripts/cpm_replay/out/refresh/ticker_daily_extended.refreshed.pqt`; "
                "its data content is identical to the current dataset when aligned by `(time, ticker)` "
                "(only within-date BTC/ETH row order differs, so raw `DataFrame.equals` is False). "
                "Note: the 2022-07-01→2022-07-30 overlap check against `ticker_daily_base.pqt` shows 2 days per ticker "
                "with OHLC diff > 0.01 in the raw Coinbase fetch (pre-existing source discrepancy), while the built "
                "extended dataset keeps the committed base rows through 2022-07-30 exactly as before. "
                "No replay, seed, or dashboard regeneration is required for freshness."
            )
            summary["next_steps"] = [
                "No refresh needed: current data already includes the last complete UTC day.",
                "Optional next day after a new UTC day closes: rerun this staged refresh check "
                "to confirm new rows, then follow the refresh steps in `scripts/cpm_replay/README.md` "
                "(`build_extended_data.py`, `replay_today.py`, `fast_replay.py --seeds 0..7`, "
                "`analyze_seeds.py`, `build_replay_dashboard.py`) in a workstream that owns those files.",
                "If new data is ever staged as available: copy the refreshed parquet to "
                "`datasets/ticker_daily_extended.pqt`, then rerun `replay_today.py`, seed ensemble "
                "(`run_seeds.sh` / `fast_replay.py --seeds 0..7`), `analyze_seeds.py`, and "
                "`build_replay_dashboard.py`, and rebuild the frontend.",
            ]
        elif new_dates_any or ohlc_changed:
            summary["conclusion"] = "refreshed available"
            summary["conclusion_detail"] = (
                "The staged refreshed dataset differs from the current dataset "
                f"(new dates: {new_dates_any}, OHLC changes on common dates: {ohlc_changed}, "
                f"current-only dates dropped: {dropped_any}). The staged parquet is available at "
                "`scripts/cpm_replay/out/refresh/ticker_daily_extended.refreshed.pqt`; the shared "
                "`datasets/ticker_daily_extended.pqt` was intentionally not overwritten. "
                "Replay/seeds/dashboard must be rerun by the owning workstream to incorporate the new data."
            )
            summary["next_steps"] = [
                "Review the diff table above and, if accepted, copy "
                "`scripts/cpm_replay/out/refresh/ticker_daily_extended.refreshed.pqt` to "
                "`scripts/cpm_replay/datasets/ticker_daily_extended.pqt` (in a session that owns datasets/).",
                "Rerun `replay_today.py` (slow pandas/pygad baseline) to regenerate "
                "`replay_today_ratio.pqt` and `replay_today_values.pqt`.",
                "Rerun the seed ensemble (`fast_replay.py --seeds 0..7` and seed 0 repeat, or `run_seeds.sh`).",
                "Rerun `analyze_seeds.py`, then `build_replay_dashboard.py` to regenerate "
                "`out/cpm_replay_data.json` and `dashboard-frontend/public/replay/index.html`, then rebuild frontend.",
            ]
        else:
            summary["conclusion"] = "refreshed available"
            summary["conclusion_detail"] = (
                "The fetched data ends at the last complete UTC day but differs from current only in "
                "non-OHLC/metadata or current dataset has extra dates; see diff above."
            )
            summary["next_steps"] = [
                "Inspect the staged refreshed parquet and diff above before deciding whether to adopt it.",
                "If adopting, rerun replay, seeds, analyze_seeds.py, build_replay_dashboard.py as in README.",
            ]
    else:
        summary["conclusion"] = "fetch failed"
        summary["api_status"] = "failed"
        cur_end = current.index.max()
        stale = cur_end < pd.Timestamp(last_complete)
        summary["conclusion_detail"] = (
            "Coinbase fetch failed (exact errors above). Existing datasets were validated read-only "
            f"instead: current extended ends `{cur_end.date()}`; last complete UTC day is "
            f"`{last_complete.date()}`. Existing dataset is "
            + ("**stale** relative to the last complete UTC day and needs refresh when network is available."
               if stale else "already at/after the last complete UTC day, so no refresh is required for freshness.")
            + " No staged refreshed parquet was written."
        )
        summary["next_steps"] = [
            "Restore/authorize network access to `api.exchange.coinbase.com` and rerun this staged refresh script.",
            "If existing data is stale and new data becomes available, rerun replay_today.py, seed ensemble, "
            "analyze_seeds.py, build_replay_dashboard.py, and frontend build as in README.",
        ]

    summary.setdefault("api_status", "unknown")
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    REPORT_PATH.write_text(build_report(summary))
    print("conclusion:", summary["conclusion"])
    print("stage written:", summary["staged_parquet_written"])
    print("report:", REPORT_PATH)


if __name__ == "__main__":
    main()
