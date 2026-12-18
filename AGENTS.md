# PanicRadar contributor guide

- For `/portfolio`, the research replay, or portfolio model jobs, start with the
  [Model Portfolio roadmap](docs/PORTFOLIO_ROADMAP.md). It tracks the next milestone,
  acceptance checks, and the distinction between backtests and forward results.
- For crawler development, see the [crawler roadmap](roadmap.md). Follow the
  [repository Git workflow](CLAUDE.md#git-workflow): feature branches and PRs,
  no direct pushes to `main`, no rebasing.

## Portfolio changes

1. Scope each PR to one milestone. Update its roadmap status with the PR link and
   verification evidence when the acceptance checks pass.
2. Read the [replay build notes](scripts/cpm_replay/README.md) before regenerating
   artifacts. Change the builder or templates, not just generated public files.
   Keep provider datasets, seed runs, and checkpoints out of Git.
3. Never substitute mock data for missing model output. Keep the model, decision
   date, costs, and research status visible. A backtest is not a live signal.
4. For artifact changes, run `uv run pytest tests/test_cpm_replay_artifacts.py -q`
   from the repository root. For dashboard changes, run `npm ci`, `npm run lint`,
   `npm test`, `npm run build`, and `npm run verify:build` in `dashboard-frontend/`.
