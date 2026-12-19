# PanicRadar Model Portfolio roadmap

**Status:** M1 is shipped, all offline M2–M4 tooling is implemented, and server
weekly cron wiring is installed but disabled by default; activation remains gated
on approved external inputs/checkpoint and operational review. The goal is a weekly
paper portfolio where readers can see what a model allocated, what changed, what
evidence is available, and how prior decisions performed. No wallet connection or
order execution.

## Starting point

[PR #134](https://github.com/protostatis/panicradar/pull/134) shipped an illustrative
panic-rule dashboard at `/portfolio` and a separate research replay at
`/portfolio/replay`. The replay contains 552 weekly frames from 2016-05-26 through
2026-12-17. These are historical simulations, not decisions published in real time.

## Implementation status (2026-12-18)

- M1 historical model dashboard: PR #138 (replay-backed artifact and `/portfolio` UI).
- M2 private weekly inference scaffold: PR #141 (inactive until provider/checkpoint/activation gates are met).
- M3 recorded diagnostics artifact and panel: PR #140, with `/portfolio` diagnostics panel and historical frame selection; M2 snapshot diagnostics now carry recorded cutoff/audit input metadata, while replay-only inputs and real feature attribution remain explicitly unavailable.
- M4 immutable forward ledger foundation: PR #139; read-only API and `/portfolio` paper section are surfaced separately. PR #156 added checkpoint-backed inference adapter, private run/publication/outcome CLIs, and ledger admin/backup tooling. No forward records are currently published and no production activation/live signals are enabled.
- Closure tooling: `evaluate_research_gates.py` produces a provisional gate report with missing-evidence gates explicitly marked; `verify_portfolio_activation.py` performs a read-only activation preflight; `build_m2_snapshot_diagnostics.py` turns a recorded M2 snapshot into panel-compatible diagnostics with recorded cutoff/audit input metadata.
- Server weekly cron scaffold: `deploy/portfolio-weekly.sh` is installed by `deploy/release.sh` with weekly inference, outcome evaluation, and forward-ledger backup cron entries; `/opt/crypto-sentiment/portfolio.env` defaults disabled; API mounts the portfolio directory read-only and reads `PANICRADAR_FORWARD_LEDGER_PATH=/app/portfolio/forward.sqlite`. See `docs/PORTFOLIO_CRON.md`. No live provider, checkpoint, or forward record is activated.

## M1 — Drive the dashboard from replay artifacts · Next

- Generate a versioned dashboard artifact from the same [replay payload](../scripts/cpm_replay/out/cpm_replay_data.json)
  used by the replay. Include model and run identity, source, coverage dates,
  weekly BTC/ETH/USD weights, equity, costs, and research status. This step should
  work from the reviewed JSON without retraining or fetching provider data.
- On `/portfolio`, default to **Macro Allocator** (experimental), offer **Adaptive
  Core**, and compare against **Fixed Mix 60/30/10**, rebalanced weekly. Switching
  models updates the dated allocation, changes from last week, history, decision
  log, performance, and link to the corresponding replay policy together.
- Keep the illustrative rules concept at `/portfolio/full`. Remove sample panic
  triggers, SOL weights, action probabilities, and invented explanations from the
  model view. Show observed changes, not guessed reasons.
- Show the last covered date, not “today.” For missing or invalid data, show an
  unavailable state with a replay link. Never silently switch models or show mock numbers.

**Done when:** a clean checkout can reproduce the dashboard artifact; tests compare
both models against replay dates, weights, and equity, including the warmup boundary.
Test malformed data and wrong model variants. Verify model switching and unavailable
states on desktop and mobile. No scheduled inference is required for this milestone.

## M2 — Automate weekly inference · Planned after M1

- Define the UTC decision cutoff, input availability rules, and freshness deadline.
  Capture the data available at the cutoff, run versioned models, and validate dates,
  asset order, and finite, nonnegative weights summing to one within rounding tolerance.
- Start with private scheduled runs. Publish a complete snapshot only after checks
  pass. On failure, alert the operator and mark the last valid snapshot stale with
  its original date, or show unavailable if none exists.

**Done when:** rerunning the same model and cutoff cannot duplicate a decision;
late, missing, or invalid inputs cannot replace a valid snapshot. Demonstrate a
failed run and recovery before enabling automatic publication.

## M3 — Explain decisions with recorded evidence · Planned after M2

- Show dated model inputs, allocation deltas, and disagreement across seeds.
  Label sensitivity estimates as diagnostics, not causal explanations or confidence
  in future returns. Keep unsupported explanations unavailable.

**Done when:** each displayed diagnostic can be traced to the selected run and
decision date. Missing diagnostics leave the verified allocation usable.

## M4 — Track forward paper performance · Planned after M2

- Record each published decision before its return window starts, including the
  publication time, model version, input cutoff, weights, benchmark, and cost rule.
  Append outcomes after the window closes; record corrections without overwriting history.
- Start a separate forward series at the first eligible publication. Never backfill
  it from the replay or splice simulated results into the forward track record.

**Done when:** the ledger reproduces reported returns, an open week has no realized
result, and a retry or later model revision cannot rewrite a published decision.

## Rules for every milestone

- **Timing:** equity at a frame reflects earlier allocations. Weights chosen at that
  frame apply to the following week. Compare strategies over the same dates and base.
- **Macro Allocator:** identify `ppo_macro_wf_early` explicitly. The [builder](../scripts/cpm_replay/build_replay_dashboard.py)
  defaults to Price-Only Allocator when present; neither that model nor the frozen
  macro variant is interchangeable with the early walk-forward run. Fixed Mix warmup
  runs through 2018-12-20. Active decisions start 2018-12-27; the first active return
  ends 2019-01-03. Distinguish full-period and active-only metrics.
- **Ensembles and costs:** Macro Allocator compounds one portfolio of averaged target
  weights and charges 10 bps per unit of L1 turnover during active weeks. Adaptive
  Core averages seed weights and equity separately. Use its recorded equity; do not
  reconstruct it from mean weights. Adaptive Core and replay benchmarks omit explicit costs.
- **Research status:** label simulations and forward paper results separately, not as
  live trading or investment advice. Keep previews `noindex` and out of the sitemap.
  The [research protocol](../scripts/cpm_replay/RESEARCH_PROTOCOL.md) and
  [findings review](../scripts/cpm_replay/PPO_FINDINGS_REVIEW.md) document outstanding
  validation checks and reconstructed macro history. Automation does not establish
  model validity or confer rights to redistribute provider data.

## Implementation status / external activation gates

All code-automatable pieces are now present: checkpoint-backed inference adapter,
explicit private run, M2-to-M4 publication, outcome evaluator, local ledger
administration/backup CLIs, provisional research-gate evaluator, read-only activation
preflight, and M2-snapshot diagnostics with recorded input metadata. These are
offline building blocks, not activation. Remaining gates are an approved real PIT
input provider/data with provenance, an approved checkpoint manifest, demonstrated
failure and recovery with those inputs, operator-reviewed production migration,
scheduler and alerting, automated backup/restore drills, completion of the
pre-registered research gates, and the first eligible forward record. No live
provider or schedule was enabled and no forward record was created.

## Server weekly cron

Cron wiring is implemented in `deploy/portfolio-weekly.sh` and installed by
`deploy/release.sh`; it is disabled until `/opt/crypto-sentiment/portfolio.env`
sets `PORTFOLIO_CRON_ENABLED=1`. It supports `weekly` (M2 inference plus optional
approved forward publication), `outcomes` (closed-window evaluation from an
authorized price snapshot), and `backup` (online ledger backup). The API container
mounts `/opt/crypto-sentiment/portfolio` read-only and reads the forward ledger
when present. See [PORTFOLIO_CRON.md](PORTFOLIO_CRON.md).

Still required before enabling: approved PIT input producer writing
`inputs/current.json`, approved checkpoint manifest/checkpoint, authorized price
snapshot producer, operator-reviewed publication window/config, alerting and
backup/restore drill, and first eligible forward record. No live values or records
are fabricated by the cron scaffold.
