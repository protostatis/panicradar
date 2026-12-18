# M2 to M4 publication bridge

`publish_validated_snapshot` explicitly accepts a validated M2 snapshot and caller-supplied immutable publication context, then writes one decision to `ForwardLedger`. It rejects invalid status, unknown model/variant (currently only `ppo_macro_wf_early` / `early_yearly_walkforward_macro`), malformed weights, late inputs, mismatched UTC decision date, and missing or inconsistent cost assumptions. An explicit input cutoff takes precedence; snapshot `cutoff` is only a fallback. Stable derived IDs make identical retries idempotent; ledger conflicts reject changed content. This bridge never appends outcomes.

This is not activation: no M2 publisher calls it, no scheduler or live record is enabled, and no production data is used. Real operation still requires an approved M2 publisher, scheduled invocation, point-in-time provider/checkpoint, production migration, and UI/API work. It does not backfill replay artifacts. Tests use temporary SQLite only.
