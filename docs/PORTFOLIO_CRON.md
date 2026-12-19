# Portfolio weekly cron runbook

The production server has a **disabled by default** cron wrapper for the M2
inference/M4 publication/outcome pipeline. It is installed by `deploy/release.sh`
as `/opt/crypto-sentiment/scripts/portfolio-weekly.sh`; configuration is outside
Git at `/opt/crypto-sentiment/portfolio.env` (see
[`deploy/portfolio.env.example`](../deploy/portfolio.env.example)).

## Installed cron entries

| Schedule (UTC) | Mode | Purpose |
|---|---|---|
| Monday 00:15 | `weekly` | Run private M2 inference; optionally publish to forward ledger when `PORTFOLIO_PUBLISH_ENABLED=1` |
| Monday 00:45 | `outcomes` | Evaluate closed return windows from the configured weekly price file |
| Daily 01:00 | `backup` | Online backup of the forward ledger under `/opt/crypto-sentiment/portfolio/backups` |

The wrapper shares the deployment reconcile lock file, uses a 900 s hard timeout,
the existing `crypto-sentiment-crawler:current` image (which includes the replay
worker Python code, not research data/binaries), and writes logs under
`/opt/crypto-sentiment/logs/portfolio-*.log`.

## Enforced preflight and acknowledgements

Scheduled jobs do not start until all three operator acknowledgements are set in
the config:

```dotenv
PORTFOLIO_ACK_SCHEDULER=1
PORTFOLIO_ACK_ALERTING=1
PORTFOLIO_ACK_BACKUP_RESTORE=1
```

These are attestations, not independent validation. Before each Docker job the
wrapper invokes `scripts/cpm_replay/verify_portfolio_activation.py` with the
matching phase and all three `--acknowledge-*` flags:

- `weekly`: requires captured input, checkpoint manifest, adapter dry-run
  inference, and acknowledgements; an existing M2 store must be valid, while a
  missing/stale store is allowed for first run/recovery.
- `publish`: requires a verified forward ledger and acknowledgements. Initialize
  the ledger before enabling publication (`forward_ledger_admin.py init`).
- `outcomes` / `backup`: require a verified forward ledger and acknowledgements;
  backup is a no-op before the ledger exists.

Any preflight failure blocks the command. The verifier is read-only and never
fetches provider data or creates a publication.

## Enablement

1. Create `/opt/crypto-sentiment/portfolio/` subdirectories and place approved
   artifacts inside it:
   - `inputs/current.json` — captured input snapshot (`panicradar.weekly_inputs.v1`)
   - `checkpoint/manifest.json` plus the approved checkpoint file
   - `prices/current.json` — authorized weekly price snapshot for outcomes
   - benchmark weights in config; previous weights can be omitted after the first
     publication (derived from the latest ledger decision)
2. Copy `deploy/portfolio.env.example` to `/opt/crypto-sentiment/portfolio.env`
   and edit paths/timestamps. All data paths must be under `PORTFOLIO_DATA_ROOT`;
   they are mounted into the worker at `/app/portfolio/...`.
3. Initialize and verify the forward ledger if publication/outcomes will be used:

   ```bash
   docker run --rm -v /opt/crypto-sentiment/portfolio:/app/portfolio \
     crypto-sentiment-crawler:current \
     uv run python scripts/cpm_replay/forward_ledger_admin.py init \
       --ledger /app/portfolio/forward.sqlite
   ```

4. Run the read-only activation preflight manually in the crawler image with the
   supplied files and explicit acknowledgements for scheduler/alerting/restore
   gates. Complete an operator-reviewed backup/restore drill and configure
   alerting before setting the three `PORTFOLIO_ACK_*` flags.
5. Start with `PORTFOLIO_CRON_ENABLED=1`, the acknowledgements set, and publication
   disabled; run `/opt/crypto-sentiment/scripts/portfolio-weekly.sh weekly`
   manually and verify logs/M2 status. Enable `PORTFOLIO_PUBLISH_ENABLED=1` only
   after the operator approves the first eligible forward decision; set
   `PORTFOLIO_PREVIOUS_WEIGHTS_JSON` for the first publication and omit it for
   automatic subsequent weeks.
6. Verify `/api/portfolio/forward` and `/api/portfolio/weekly-diagnostics` show the
   new decision/evidence and that backups verify. Restore remains an
   operator-reviewed manual drill.

## Publication timing guarantee

For automatic publication the CLI sets `published_at` to the current UTC run time
and derives the return window deterministically: `window_start` is the first
Monday 00:00 UTC at least 24 hours after publication, and `window_end` is seven
days later. The ledger and CLI reject `window_start <= published_at`, so a normal
job (hard timeout 15 minutes) completes publication strictly before the return
window starts. Explicit `PORTFOLIO_PUBLISHED_AT` / `PORTFOLIO_WINDOW_START` /
`PORTFOLIO_WINDOW_END` overrides are allowed only when they preserve strict
ordering.

## Dashboard integration

Historical replay artifacts (`/replay/portfolio_models.json` and
`/replay/portfolio_diagnostics.json`) remain immutable historical simulations and
are never mutated by cron. Weekly M2 snapshots are exposed read-only at
`/api/portfolio/weekly-diagnostics` from `PANICRADAR_M2_STORE_PATH` and displayed
in a separate “Weekly paper inference” panel (including stale state with original
date/values). Published forward decisions and appended outcomes continue to appear
via `/api/portfolio/forward` from `PANICRADAR_FORWARD_LEDGER_PATH`. Both stores
use rollback-journal (DELETE) mode so the API can read them from a read-only
mounted directory.

## External prerequisites still required

The cron wiring does **not** provide a live market/macro input collector, trained
checkpoint, authorized price source, PIT audit, production alert channel, or
production data migration. Until those are supplied and reviewed, the wrapper is
a disabled/fail-closed scaffold; no live signal, order execution, or investment
advice is created. The weekly job fails closed and preserves the last valid M2
snapshot if inputs/checkpoint are missing or invalid. Research gates remain a
separate blocker and currently report `do_not_promote`.
