# Recorded diagnostics artifact (M3 integration contract)

This standalone builder only summarizes facts retained in the committed replay JSON. It does not infer causes, sensitivities, or confidence in returns. Example:

```sh
python3 scripts/cpm_replay/build_recorded_diagnostics.py \
  --model ppo_macro_wf_early --date 2026-12-17 --out /tmp/m3-diagnostics.json
python3 scripts/cpm_replay/build_portfolio_diagnostics.py
python3 -m unittest tests/test_recorded_diagnostics.py
```

The artifact includes schema version, model/date, source SHA-256, target weights, the per-asset change from the previous frame, and seed-weight dispersion where seed weights were recorded. Frame weights are decisions for the following week. Macro frames through 2018-12-20 are explicitly marked as static warmup, not active decisions. Every unsupported field has an explicit unavailable reason; malformed source, wrong variant, missing/duplicate date fail rather than substituting numbers. Consumers should treat unavailable diagnostics independently from allocation validity.

Macro proxy snapshots are not committed; PPO mean-action feature sensitivities were not retained. Adaptive Core has no recorded attribution and committed per-seed weights are evidence of dispersion only, not a feature attribution or uncertainty estimate. Adaptive Core omits an explicit cost field; don't interpret that as zero costs. `cutoff` is not recorded. The model output JSONs are historical simulations, not live decisions or investment advice. No provider data is downloaded or duplicated.

## Frontend integration

`build_portfolio_diagnostics.py` emits the latest-date diagnostics bundle
(`dashboard-frontend/public/replay/portfolio_diagnostics.json`) from the same
committed replay artifacts. `dashboard-frontend/src/utils/recordedDiagnostics.js`
validates the bundle and binds each model entry to its expected model, decision
date, and provenance source. `RecordedDiagnosticsPanel` is mounted on
`/portfolio` for the selected model when the bundle date and source match the
selected model's latest frame; missing/mismatched diagnostics show an explicit
unavailable note without hiding the allocation or history.

`/portfolio` now includes an accessible historical frame selector: compact
history entries provide recorded weights, prior-frame deltas, seed disagreement,
and warmup status for every replay date, while shared provenance/metadata/costs
come from the latest model entry. The resolver validates model/date/source
binding; missing or malformed history shows an unavailable diagnostics panel
without hiding the allocation or history.

The bundle's `inputs` and `cutoff` remain explicitly unavailable until M2
captures versioned input snapshots and publication cutoffs; real feature
attribution remains open M3 work. The component is lint/build-checked and the
route is smoke-tested, while dedicated component-rendering tests are still
needed before full M3 acceptance.

M1 can call `build(source, model, date)` or consume its output JSON. M2 needs
to capture versioned input snapshots and cutoffs; a future additive schema can
supply those snapshots and explicitly computed, documented perturbation tests.
M4 publication/forward-ledger traceability is separate and not asserted by
this replay-derived artifact. These deliverables are integration-ready, not a
claim that roadmap M3 is complete in the UI.
