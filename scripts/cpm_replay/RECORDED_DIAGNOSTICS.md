# Recorded diagnostics artifact (M3 integration contract)

This standalone builder only summarizes facts retained in the committed replay JSON. It does not infer causes, sensitivities, or confidence in returns. Example:

```sh
python3 scripts/cpm_replay/build_recorded_diagnostics.py \
  --model ppo_macro_wf_early --date 2026-12-17 --out /tmp/m3-diagnostics.json
python3 -m unittest tests/test_recorded_diagnostics.py
```

The artifact includes schema version, model/date, source SHA-256, target weights, the per-asset change from the previous frame, and seed-weight dispersion where seed weights were recorded. Frame weights are decisions for the following week. Macro frames through 2018-12-20 are explicitly marked as static warmup, not active decisions. Every unsupported field has an explicit unavailable reason; malformed source, wrong variant, missing/duplicate date fail rather than substituting numbers. Consumers should treat unavailable diagnostics independently from allocation validity.

Macro proxy snapshots are not committed; PPO mean-action feature sensitivities were not retained. Adaptive Core has no recorded attribution and committed per-seed weights are evidence of dispersion only, not a feature attribution or uncertainty estimate. Adaptive Core omits an explicit cost field; don't interpret that as zero costs. `cutoff` is not recorded. The model output JSONs are historical simulations, not live decisions or investment advice. No provider data is downloaded or duplicated.

## Frontend integration seam

The branch also includes `dashboard-frontend/src/utils/recordedDiagnostics.js`
(validated parser/formatters with strict semantic checks) and
`dashboard-frontend/src/components/portfolio/RecordedDiagnosticsPanel.jsx` (a
responsive, accessible panel that renders recorded evidence and explicitly
labels unavailable fields). The parser and formatters are covered by `npm test`
in `dashboard-frontend/`; the component is lint-checked and built into the app
only when imported, but has not yet been rendering-tested or mounted on
`/portfolio`. M1's dashboard artifact/page and M3's component should be
connected in the integration PR so the selected model and decision date are
shared explicitly.

M1 can call `build(source, model, date)` or consume its output JSON. M2 needs
to capture versioned input snapshots and cutoffs; a future additive schema can
supply those snapshots and explicitly computed, documented perturbation tests.
M4 publication/forward-ledger traceability is separate and not asserted by
this replay-derived artifact. These deliverables are integration-ready, not a
claim that roadmap M3 is complete in the UI.
