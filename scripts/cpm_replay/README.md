# CPM Replay — research artifact

Self-contained weekly walk-forward replay dashboard embedded in the PanicRadar
frontend at `/portfolio/replay` (static HTML in
`dashboard-frontend/public/replay/index.html`).

## Provenance and scope

- **Model:** `crypto_portfolio_manager` weekly walk-forward GA/LSTM allocator over
  BTC / ETH / USD. 8-seed ensemble (`datasets/seed_runs/seed_0.npz` …
  `seed_7.npz`).
- **Window:** 2016-05-26 → 2026-12-17, 552 weekly frames.
- **Benchmarks:** static 60/30/10, equal weight, 1-week momentum, BTC, ETH.
- **Important:** this is a separate research model. It is **not** the
  PanicRadar panic-conditioned rules model shown on `/portfolio`, and not the
  PPO prototype from `General-Portfolio-Manager`. It is a research backtest,
  not live results and not investment advice.
- Its own glossary notes that the smoother ride comes mainly from the cash
  cushion and that 2022–2026 active timing added nothing measurable over equal
  weight.

## Layout

```
scripts/cpm_replay/
  build_replay_dashboard.py   # joins datasets + seed runs -> JSON + HTML
  replay_template.html        # full HTML/CSS/JS source; __DATA__ placeholder
  algorithms_template.html    # LaTeX-style mini paper -> public/replay/algorithms.html
  fast_replay.py              # vectorized weekly replay for one or more seeds
  replay_today.py             # original pandas/pygad weekly replay (slow)
  portfolio_model.py          # LSTMModel definition used by the replays
  build_extended_data.py      # fetches Coinbase daily candles and extends OHLC
  run_seeds.sh                # runs seeds 0-7 + determinism repeat in parallel
  analyze_seeds.py            # seed variance / benchmark diagnostics
  datasets/                   # committed research inputs (~1.2 MB)
    ticker_daily_base.pqt           # 2015-07 → 2022-07-30 base OHLC
    ticker_daily_extended.pqt       # 2015-07 → 2026-12-17 merged OHLC
    replay_today_ratio.pqt          # seed-0 baseline weights
    replay_today_values.pqt         # seed-0 baseline values
    seed_runs/seed_{0..7}.npz       # 8-seed ensemble outputs
    seed_runs/seed_0_rep.npz        # determinism repeat of seed 0
    portfolio_seed0_committed.pqt   # committed notebook seed-0 reference
    rerun_full_values.pqt           # earlier rerun reference values
  out/
    cpm_replay_data.json            # generated payload embedded in the HTML
```

## Regenerate the dashboard HTML

To reproduce the current public replay (Adaptive Core + Macro Allocator):

```bash
cd scripts/cpm_replay
uv run --quiet --python 3.11 \
  --with "pandas<3" --with "numpy<2" --with "pyarrow<18" \
  python build_replay_dashboard.py \
  --challenger-json out/ppo_macro_wf_early_replay_data.json
```

Without `--challenger-json`, the builder picks `out/ppo_replay_data.json`
(Price-Only Allocator) when present; use `--no-challenger` for CPM-only.
If datasets or seed runs changed, first rerun the relevant exporter
(`ppo_macro/export_wf_early_challenger.py`, `ppo_macro/export_challenger.py`,
or `ppo/runner.py`) so the challenger JSON is current.

Outputs:

- `scripts/cpm_replay/out/cpm_replay_data.json`
- `dashboard-frontend/public/replay/index.html` (default `--html-out`; pass
  `--json-out` / `--html-out` to override)
- `dashboard-frontend/public/replay/algorithms.html` — the LaTeX-style
  mini paper (linked from the replay header and `/portfolio/replay` wrapper;
  supports `index.html?policy=ch` / `?show=mom` jump links).

Then rebuild the frontend with `cd dashboard-frontend && npm run build`.
The builder is deterministic: on the committed datasets it reproduces the same
JSON/HTML as the reviewed artifact (552 frames; latest weights BTC 33.4% /
ETH 29.35% / USD 37.25%).

## Regenerate the seed ensemble (optional, slow)

Requires torch + pygad via `uv`; takes several minutes:

```bash
bash scripts/cpm_replay/run_seeds.sh
```

Runs `fast_replay.py --seeds 0..7` plus a repeat of seed 0 (`_rep`) in
parallel into `datasets/seed_runs/`.

## Refresh market data (optional, network)

```bash
cd scripts/cpm_replay
uv run --quiet --python 3.11 \
  --with "pandas<3" --with "numpy<2" --with "pyarrow<18" \
  python build_extended_data.py
```

Fetches Coinbase Exchange daily candles from 2022-07-01 through the last
complete UTC day, validates overlap against `ticker_daily_base.pqt`, and
overwrites `datasets/ticker_daily_extended.pqt`. To regenerate the baseline and
ensemble after refreshing data:

1. `replay_today.py` — original pandas/pygad replay (slow) writes
   `replay_today_ratio.pqt` / `replay_today_values.pqt`
2. `fast_replay.py --seeds 0` (or `run_seeds.sh`) — vectorized seed runs
3. `analyze_seeds.py` — diagnostics
4. `build_replay_dashboard.py` — rebuild JSON + static dashboard

## Provenance and licensing

- Adaptive Core code and datasets are adapted from the same author’s research
  repository `Zhimin90/crypto_portfolio_manager` (no upstream LICENSE file was
  present at the time of porting; this repository’s author should confirm
  ownership/attribution before public redistribution). General-Portfolio-Manager
  ideas were reviewed but its code was not copied (MIT; see
  `PPO_FINDINGS_REVIEW.md`).
- Daily BTC/ETH OHLC data is derived from Coinbase Exchange public candles plus
  the committed base history; macro proxies (VIX, DXY, 10Y, S&P 500) are
  reconstructed from yfinance. These files are included as research fixtures;
  confirm market-data redistribution terms before public/marketing deployment.
- All replay/strategy results are backtests and research previews — not live
  performance and not investment advice. Macro Allocator is not the
  pre-registered frozen protocol and its gates have not all passed.

## Display names (replay / dashboard)

- **Adaptive Core** — the CPM weekly walk-forward GA/LSTM allocator (formerly "AI" / "AI replay"); ~1/3 cash cushion, BTC/ETH split.
- **Macro Allocator** — the macro-conditioned early walk-forward policy (technically PPO v0; formerly "PPO macro WF 2019–26"); 2016–2018 static 60/30/10 warmup, active from 2018-12-27 decision.
- **Fixed Mix 60/30/10** — constant-weight 60% BTC / 30% ETH / 10% cash, rebalanced back to target weekly (formerly "Static 60/30/10").
- **Price-Only Allocator** — the separate price-only PPO v0 research artifact (formerly "PPO v0").

## Research protocol and data refresh

- **Pre-registered PPO research protocol:** [`RESEARCH_PROTOCOL.md`](RESEARCH_PROTOCOL.md) —
  hypotheses, point-in-time data boundary, splits, execution/cost conventions,
  baselines, ablations, and worthiness/kill gates for the price-only PPO v0
  challenger.
- **PPO spike findings review:** [`PPO_FINDINGS_REVIEW.md`](PPO_FINDINGS_REVIEW.md) —
  independent check of the macro-conditioned PPO results (including the
  locked-test cut), protocol gate status, caveats, and integration plan.
- **PPO macro research implementation:** [`ppo_macro/README.md`](ppo_macro/README.md) —
  adapted code, datasets (`datasets/macro_daily.pqt`), seed runs, and
  `export_challenger.py` for the replay dashboard challenger.
- **Price-only PPO v0 implementation:** `ppo/` + [`out/ppo_v0_report.md`](out/ppo_v0_report.md)
  + `out/ppo_replay_data.json` — protocol-disciplined 8-seed validation-selected
  price-only challenger (does not beat equal/CPM/trend on locked test).
- **Challenger choice:** `build_replay_dashboard.py` defaults to
  `out/ppo_replay_data.json` (price-only PPO v0) when present. The current
  public replay is built with the early walk-forward macro challenger:
  `--challenger-json out/ppo_macro_wf_early_replay_data.json` (full 552 frames,
  2016-05-26 → 2026-12-17 with declared static 60/30/10 warmup through
  2018-12-20 and active PPO from 2018-12-27 decision; 8 seeds; PPO overlaps
  static until 2018-12-27). Other artifacts: `out/ppo_macro_replay_data.json`
  (frozen macro 2021-12-30 → 2026), `out/ppo_replay_data.json` (price-only PPO
  v0 2022 → 2026). `--no-challenger` builds CPM-only. See
  `PPO_FINDINGS_REVIEW.md` for comparison and caveats.
- **Latest freshness check:** [`out/refresh/report.md`](out/refresh/report.md) —
  run 2026-12-18; Coinbase daily candles through 2026-12-17 reproduce the
  committed extended dataset exactly (no new dates, no rerun needed). Staged
  refresh artifacts live under `out/refresh/`.

## Notes

- The replay is embedded on `/portfolio/replay` via an iframe pointing at
  `/replay/index.html?noguide=1`; the wrapper labels it as a separate GA/LSTM
  research model (not the PanicRadar rules model).
- `replay_template.html` is the UI source: UI, modals, tooltips, chart drawing,
  keyboard controls. The builder injects `out/cpm_replay_data.json` into the
  `__DATA__` placeholder.
- No external JS/CSS dependencies; the HTML/CSS/JS is self-contained.
