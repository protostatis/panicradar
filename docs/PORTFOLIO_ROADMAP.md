# PanicRadar Model Portfolio roadmap

**Status (2026-12-19):** M1 is shipped, M2–M4 engineering is implemented and
deployed in v1.53.0, and the product owner has explicitly promoted Macro Allocator
as an **experimental paper strategy under a documented override**
([PORTFOLIO_PROMOTION_OVERRIDE.md](PORTFOLIO_PROMOTION_OVERRIDE.md)). **Operational
activation remains disabled** and **research validation is not complete**: the
pre-registered gate report remains `do_not_promote`. The goal is a weekly paper
portfolio where readers can see what a model allocated, what changed, what evidence
is available, and how prior decisions performed. No wallet connection or order
execution.

We track three separate definitions of done:

- **Engineering complete:** code, artifacts, read-only APIs/UI, tests, and
  fail-closed deployment wiring exist in the repository.
- **Operationally activated:** approved PIT input/checkpoint/price producers,
  operator acknowledgements, alerting, backup/restore drill, and production
  migration are in place and a real schedule has run successfully.
- **Research validated:** the pre-registered research protocol gates pass. They
  currently do not; the owner override is a product/positioning decision, not a
  research-gate pass.

## Starting point

[PR #134](https://github.com/protostatis/panicradar/pull/134) shipped an illustrative
panic-rule dashboard at `/portfolio` and a separate research replay at
`/portfolio/replay`. The replay contains 552 weekly frames from 2016-05-26 through
2026-12-17. These are historical simulations, not decisions published in real time.

## Implementation status (2026-12-19)

- M1 historical model dashboard: **complete** — PR #138 (replay-backed artifact and `/portfolio` UI), with historical frame selection and verified unavailable states.
- M2 private weekly inference: **engineering complete, operationally inactive** — PR #141 scaffold, PR #156 checkpoint-backed adapter and private run CLI, PR #158 activation preflight/diagnostics; PR #159 adds enforced cron preflights, automatic future weekly windows, and the read-only weekly diagnostics API/panel.
- M3 recorded diagnostics: **historical complete; weekly connection implemented** — PR #140 artifact, PR #153 historical frame history, PR #158 M2 snapshot diagnostics; PR #159 exposes the latest recorded M2 snapshot through `/api/portfolio/weekly-diagnostics` and `/portfolio` without mixing it with replay evidence.
- M4 immutable forward ledger: **engineering complete, operationally inactive** — PR #139 ledger foundation, PR #144 publication bridge, PR #147/#148 read-only API/UI, PR #150/#152 outcome evaluator/price provider, PR #156 CLIs/admin backup; PR #159 enforces strictly future publication windows and cron preflights. No forward records are currently published.
- Closure tooling: `evaluate_research_gates.py` produces a provisional gate report with missing-evidence gates explicitly marked; `verify_portfolio_activation.py` performs a read-only activation preflight and phase-scoped cron checks; `build_m2_snapshot_diagnostics.py` turns a recorded M2 snapshot into panel-compatible diagnostics with recorded cutoff/audit input metadata.
- Server weekly cron and dashboard integration: `deploy/portfolio-weekly.sh` is installed by `deploy/release.sh` with weekly inference, outcome evaluation, and forward-ledger backup cron entries. It requires explicit operator acknowledgements, runs the phase preflight before each job, and is disabled by default in `/opt/crypto-sentiment/portfolio.env`. The API mounts `/opt/crypto-sentiment/portfolio` read-only, reads the forward ledger at `PANICRADAR_FORWARD_LEDGER_PATH`, and reads the M2 store at `PANICRADAR_M2_STORE_PATH` for weekly diagnostics. See `docs/PORTFOLIO_CRON.md`. No live provider, checkpoint, or forward record is activated.
- Macro Allocator promotion override: owner decision recorded in [PORTFOLIO_PROMOTION_OVERRIDE.md](PORTFOLIO_PROMOTION_OVERRIDE.md); `/portfolio` labels Macro Allocator as **Experimental paper**, while the override metadata/provenance keeps the gate report `do_not_promote` visible and operational activation remains disabled.

## M1 — Drive the dashboard from replay artifacts · Complete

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
**Status:** complete (PR #138; artifact reproducibility and UI states verified).

## M2 — Automate weekly inference · Engineering complete, inactive

- Define the UTC decision cutoff, input availability rules, and freshness deadline.
  Capture the data available at the cutoff, run versioned models, and validate dates,
  asset order, and finite, nonnegative weights summing to one within rounding tolerance.
- Start with private scheduled runs. Publish a complete snapshot only after checks
  pass. On failure, alert the operator and mark the last valid snapshot stale with
  its original date, or show unavailable if none exists.
- Cron wrapper enforces the operator acknowledgement config and runs a read-only
  phase preflight before inference/publication/outcome/backup commands. A weekly
  preflight failure appends a failed attempt event without replacing the last valid
  snapshot, so the dashboard marks it stale. The latest recorded snapshot and stale
  state are exposed separately on `/portfolio` through the read-only weekly
  diagnostics API without mutating the historical replay JSON.

**Done when:** rerunning the same model and cutoff cannot duplicate a decision;
late, missing, or invalid inputs cannot replace a valid snapshot. Demonstrate a
failed run and recovery before enabling automatic publication.
**Engineering status:** complete in tests (idempotent retry/conflict tests,
failed-run preservation/recovery, stale visibility, preflight and cron tests).
**Operational status:** inactive until approval gates below are met.

## M3 — Explain decisions with recorded evidence · Historical complete; weekly integration implemented

- Show dated model inputs, allocation deltas, and disagreement across seeds.
  Label sensitivity estimates as diagnostics, not causal explanations or confidence
  in future returns. Keep unsupported explanations unavailable.
- Historical replay diagnostics remain bound to the selected replay date. The
  latest weekly M2 snapshot is served from the read-only M2 store with recorded
  cutoff/input metadata and displayed in a separate “Weekly paper inference” panel;
  missing evidence remains explicitly unavailable.

**Done when:** each displayed diagnostic can be traced to the selected run and
decision date. Missing diagnostics leave the verified allocation usable.
**Status:** historical diagnostics and M2 snapshot integration complete; live
feature attribution/policy sensitivity remain unavailable until recorded by a
future approved model run.

## M4 — Track forward paper performance · Engineering complete, inactive

- Record each published decision before its return window starts, including the
  publication time, model version, input cutoff, weights, benchmark, and cost rule.
  Append outcomes after the window closes; record corrections without overwriting history.
- Start a separate forward series at the first eligible publication. Never backfill
  it from the replay or splice simulated results into the forward track record.
- Publication CLI derives a deterministic future weekly UTC window from the M2
  cutoff (`[cutoff+7d, cutoff+14d)`) with a 24h publication deadline; late
  recovery is refused as missed-window rather than colliding with the next cutoff,
  the ledger enforces `published_at < window_start` and rejects overlapping windows,
  and cron forbids timing overrides. Cron preflight requires an initialized verified
  ledger before publication.

**Done when:** the ledger reproduces reported returns, an open week has no realized
result, and a retry or later model revision cannot rewrite a published decision.
**Engineering status:** complete in tests (immutable ledger, outcome corrections,
retry/idempotency, strict timing, read-only API/UI, backup/admin CLI).
**Operational status:** no first forward record exists yet; forward API remains
explicitly unavailable/empty until real publication.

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
  live trading or investment advice. The 2026-12-19 owner override changes only
  Macro Allocator's experimental-paper positioning; it does not alter gate output
  or operational activation. Keep previews `noindex` and out of the sitemap.
  The [research protocol](../scripts/cpm_replay/RESEARCH_PROTOCOL.md) and
  [findings review](../scripts/cpm_replay/PPO_FINDINGS_REVIEW.md) document outstanding
  validation checks and reconstructed macro history. Automation does not establish
  model validity or confer rights to redistribute provider data.

## Implementation status / external activation gates

### Engineering complete in repository

All code-automatable pieces are present: checkpoint-backed inference adapter,
explicit private run, M2-to-M4 publication with cutoff-derived non-overlapping
weekly windows, outcome evaluator, local ledger administration/backup CLIs,
provisional research-gate evaluator, activation preflight with phase-scoped cron
checks, failure-attempt recording/stale propagation, M2-snapshot diagnostics,
server cron wrapper with enforced acknowledgements/preflights, read-only forward
ledger API/UI, and read-only weekly diagnostics API/UI. The historical replay JSON
artifacts remain deliberately immutable; weekly M2 and forward updates are served
from read-only SQLite stores, never mixed into the historical replay artifact.

### Operationally blocked (not enabled)

Remaining gates are an approved real PIT input provider/data with provenance, an
approved checkpoint manifest/checkpoint, an authorized weekly price snapshot
producer, demonstrated failure and recovery with those inputs, operator-reviewed
production migration, scheduler/alerting configuration, automated backup/restore
drills, and the first eligible forward record. No live provider or schedule was
enabled and no forward record was created.

### Research validation (not complete)

`evaluate_research_gates.py` currently reports `do_not_promote`: G1 materiality
and G4 robustness fail; G2 cost stress, G3 risk-matched, G5 multiple testing, and
G6 incrementality require additional evidence. The product owner has recorded an
explicit experimental-paper promotion override for Macro Allocator based on
drawdown and signal-coverage rationale ([PORTFOLIO_PROMOTION_OVERRIDE.md](PORTFOLIO_PROMOTION_OVERRIDE.md)).
The gate result is unchanged; the override does not validate the model or activate
cron/publication. Completion of the pre-registered research gates remains a
separate blocker from engineering activation; automation must not imply model
validity.

## Server weekly cron and dashboard integration

Cron wiring is implemented in `deploy/portfolio-weekly.sh` and installed by
`deploy/release.sh`; it is disabled until `/opt/crypto-sentiment/portfolio.env`
sets `PORTFOLIO_CRON_ENABLED=1` and all three operator acknowledgement flags.
Before each job it runs `verify_portfolio_activation.py` in the matching phase
(`weekly`, `publish`, `outcomes`, or `backup`) with the configured acknowledgement
flags; failed preflight blocks the job. It supports `weekly` (M2 inference plus
optional approved forward publication), `outcomes` (closed-window evaluation from
an authorized price snapshot), and `backup` (online ledger backup). The API
container mounts `/opt/crypto-sentiment/portfolio` read-only and reads both the
forward ledger and M2 store when present. See [PORTFOLIO_CRON.md](PORTFOLIO_CRON.md).

Still required before enabling: approved PIT input producer writing
`inputs/current.json`, approved checkpoint manifest/checkpoint, authorized price
snapshot producer, initialized verified forward ledger, operator-reviewed
publication window/config, alerting and backup/restore drill, and first eligible
forward record. No live values or records are fabricated by the cron scaffold.
