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

The wrapper shares the deployment reconcile lock file, uses a 900 s hard timeout, the existing
`crypto-sentiment-crawler:current` image (which now includes the replay worker
Python code, not research data/binaries), and writes logs under
`/opt/crypto-sentiment/logs/portfolio-*.log`.

## Enablement

1. Create `/opt/crypto-sentiment/portfolio/` subdirectories and place approved
   artifacts inside it:
   - `inputs/current.json` — captured input snapshot (`panicradar.weekly_inputs.v1`)
   - `checkpoint/manifest.json` plus the approved checkpoint file
   - `prices/current.json` — authorized weekly price snapshot for outcomes
   - benchmark weights in config; previous weights can be omitted after the first
  publication (derived from the latest ledger decision); publication timestamps
  default to run time with a 7-day window and can be overridden in config
2. Copy `deploy/portfolio.env.example` to `/opt/crypto-sentiment/portfolio.env`
   and edit paths/timestamps. All data paths must be under `PORTFOLIO_DATA_ROOT`;
   they are mounted into the worker at `/app/portfolio/...`.
3. Run the read-only preflight manually in the crawler image with the supplied
   files and explicit acknowledgements for scheduler/alerting/restore gates.
4. Start with `PORTFOLIO_CRON_ENABLED=1` and publication disabled, run
   `/opt/crypto-sentiment/scripts/portfolio-weekly.sh weekly` manually, verify
   logs/M2 status, then enable `PORTFOLIO_PUBLISH_ENABLED=1` only after the
   operator approves the first eligible forward decision; set
   `PORTFOLIO_PREVIOUS_WEIGHTS_JSON` for the first publication and omit it for
   automatic subsequent weeks, or set explicit window overrides if required.
5. Verify `/api/portfolio/forward` shows the new decision/outcomes and that
   backups verify. Restore remains an operator-reviewed manual drill.

## External prerequisites still required

The cron wiring does **not** provide a live market/macro input collector, trained
checkpoint, authorized price source, PIT audit, monitoring/alert channel, or
production data migration. Until those are supplied and reviewed, the wrapper is
a disabled/fail-closed scaffold; no live signal, order execution, or investment
advice is created. The existing weekly `weekly` job fails closed and preserves
the last valid M2 snapshot if inputs/checkpoint are missing or invalid.
