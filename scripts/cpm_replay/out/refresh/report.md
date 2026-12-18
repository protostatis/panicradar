# CPM Replay — Daily Market Data Refresh Check

- **UTC run timestamp:** `2026-12-18T17:00:17Z`
- **Last complete UTC day:** `2026-12-17`
- **API/network status:** `ok`
- **API detail:** Coinbase Exchange public candles API reachable; 3264 raw rows fetched across ['BTC-USD', 'ETH-USD'].
- **Conclusion:** **current**

## Scope / write boundary

All writes stayed under `scripts/cpm_replay/out/refresh/`. `datasets/ticker_daily_extended.pqt`, replay outputs, seeds, and frontend files were not modified.

## Staged outputs

- Staged refreshed parquet was generated during validation (8033 rows × 6 cols, `2015-07-20 00:00:00` → `2026-12-17 00:00:00`) and not committed because it is identical to `datasets/ticker_daily_extended.pqt`.
- Report: `scripts/cpm_replay/out/refresh/report.md`
- Diagnostics JSON: `scripts/cpm_replay/out/refresh/summary.json`

## Fetch results (Coinbase Exchange daily candles, granularity=86400)

Fetched from `2022-07-01` through the last complete UTC day. Coinbase's `end` parameter is inclusive, so the raw response also contained the in-progress UTC day; those rows beyond the last complete UTC day were excluded.

| Ticker | Raw API rows | Kept rows (<= last complete day) | Dropped partial rows | Range kept |
|---|---:|---:|---:|---|
| BTC-USD | 1632 | 1631 | 1 (2026-12-18) | 2022-07-01 00:00:00 → 2026-12-17 00:00:00 |
| ETH-USD | 1632 | 1631 | 1 (2026-12-18) | 2022-07-01 00:00:00 → 2026-12-17 00:00:00 |

## Overlap validation vs `ticker_daily_base.pqt` (2022-07-01 → 2022-07-30)

| Dataset | Ticker | Base rows | Dataset rows | Common rows | Max abs OHLC diff | # OHLC diff > 0.01 | Daily ret ratio max abs diff |
|---|---|---:|---:|---:|---|---:|---|
| refreshed fetched | BTC-USD | 30 | 30 | 30 | 878.65 | 2 | 0.03693693921 |
| refreshed fetched | ETH-USD | 30 | 30 | 30 | 28.02 | 2 | 0.01626743146 |
| current extended | BTC-USD | 30 | 30 | 30 | 0 | 0 | 0 |
| current extended | ETH-USD | 30 | 30 | 30 | 0 | 0 | 0 |

Per-column overlap details (refreshed):
- **BTC-USD**: open=0 (n>0.01=0), close=878.65 (n>0.01=1), low=134.89 (n>0.01=1), high=0 (n>0.01=0); volume max abs diff=3754.725885, max rel diff=0.3947874737
- **ETH-USD**: open=0 (n>0.01=0), close=28.02 (n>0.01=1), low=5.26 (n>0.01=1), high=0 (n>0.01=0); volume max abs diff=45098.24366, max rel diff=0.3325277536

## Diff: refreshed vs current `datasets/ticker_daily_extended.pqt`

- Refreshed shape: `[8033, 6]`; current shape: `[8033, 6]`
- Columns equal: `True`; exact positional frame equals (`DataFrame.equals`): `False`
- Data content aligned by `(time, ticker)`: **equal = `True`**; same-timestamp row-order differences: `3382` rows (same dates, tickers, and values; only BTC/ETH ordering within some dates differs because base data row order within equal timestamps is preserved).

| Ticker | Refreshed rows | Current rows | Refreshed range | Current range | Common dates | New dates | Current dates missing in refreshed | Max abs OHLC diff (common) | # OHLC diff > 0.01 (common) |
|---|---:|---:|---|---|---:|---:|---:|---|---:|
| BTC-USD | 4169 | 4169 | 2015-07-20 00:00:00 → 2026-12-17 00:00:00 | 2015-07-20 00:00:00 → 2026-12-17 00:00:00 | 4169 | 0 [] | 0 | 0 | 0 |
| ETH-USD | 3864 | 3864 | 2016-05-18 00:00:00 → 2026-12-17 00:00:00 | 2016-05-18 00:00:00 → 2026-12-17 00:00:00 | 3864 | 0 [] | 0 | 0 | 0 |

Per-column common-date diffs (refreshed − current):
- **BTC-USD**: open=0 (n>0.01=0), close=0 (n>0.01=0), low=0 (n>0.01=0), high=0 (n>0.01=0), volume=0 (n>0.01=0)
- **ETH-USD**: open=0 (n>0.01=0), close=0 (n>0.01=0), low=0 (n>0.01=0), high=0 (n>0.01=0), volume=0 (n>0.01=0)

## Existing dataset integrity validation (read-only)

| Dataset | Ticker | Rows | Start | End | Duplicates | Missing dates | Gaps > 1d | NaN cells | Invalid OHLC rows |
|---|---|---:|---|---|---:|---:|---:|---:|---:|
| base (current) | BTC-USD | 2568 | 2015-07-20 00:00:00 | 2022-07-30 00:00:00 | 0 | 0 | 0 | 0 | 0 |
| base (current) | ETH-USD | 2263 | 2016-05-18 00:00:00 | 2022-07-30 00:00:00 | 0 | 2 | 1 | 0 | 0 |
| extended (current) | BTC-USD | 4169 | 2015-07-20 00:00:00 | 2026-12-17 00:00:00 | 0 | 0 | 0 | 0 | 0 |
| extended (current) | ETH-USD | 3864 | 2016-05-18 00:00:00 | 2026-12-17 00:00:00 | 0 | 2 | 1 | 0 | 0 |

- Current extended `ETH-USD` missing dates (all/sample): 2016-05-21, 2016-05-22

Staged refreshed dataset integrity:

| Ticker | Rows | Start | End | Duplicates | Missing dates | Gaps > 1d | NaN cells | Invalid OHLC rows |
|---|---:|---|---|---:|---:|---:|---:|---:|
| BTC-USD | 4169 | 2015-07-20 00:00:00 | 2026-12-17 00:00:00 | 0 | 0 | 0 | 0 | 0 |
| ETH-USD | 3864 | 2016-05-18 00:00:00 | 2026-12-17 00:00:00 | 0 | 2 | 1 | 0 | 0 |

## Conclusion

The current `datasets/ticker_daily_extended.pqt` is already current through the last complete UTC day `2026-12-17` (max date `2026-12-17`). The freshly fetched Coinbase candles reproduce the current 2022-07-31→2026-12-17 segment exactly (zero OHLC/volume differences on every common date in that range, and across the full dataset; no new dates). A staged refreshed copy was written during validation; its data content is identical to the current dataset when aligned by `(time, ticker)` (only within-date BTC/ETH row order differs, so raw `DataFrame.equals` is False), so the duplicate parquet is not committed. Note: the 2022-07-01→2022-07-30 overlap check against `ticker_daily_base.pqt` shows 2 days per ticker with OHLC diff > 0.01 in the raw Coinbase fetch (pre-existing source discrepancy), while the built extended dataset keeps the committed base rows through 2022-07-30 exactly as before. No replay, seed, or dashboard regeneration is required for freshness.

## Exact commands used

```bash
cd <repo-root>
uv run --quiet --python 3.11 --with "pandas<3" --with "numpy<2" --with "pyarrow<18" python scripts/cpm_replay/out/refresh/refresh_market_data.py
```

Network/API probe used before the run:

```bash
curl -sS -m 20 -o /dev/null -w "http=%{http_code} time=%{time_total}s\n" -A "cpm-replay/1.0" "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=86400&start=2026-12-15T00:00:00Z&end=2026-12-19T00:00:00Z"
```

## Next steps

- No refresh needed: current data already includes the last complete UTC day.
- Optional next day after a new UTC day closes: rerun this staged refresh check to confirm new rows, then follow the refresh steps in `scripts/cpm_replay/README.md` (`build_extended_data.py`, `replay_today.py`, `fast_replay.py --seeds 0..7`, `analyze_seeds.py`, `build_replay_dashboard.py`) in a workstream that owns those files.
- If new data is ever staged as available: copy the refreshed parquet to `datasets/ticker_daily_extended.pqt`, then rerun `replay_today.py`, seed ensemble (`run_seeds.sh` / `fast_replay.py --seeds 0..7`), `analyze_seeds.py`, and `build_replay_dashboard.py`, and rebuild the frontend.
