# Portfolio promotion override record

**Decision date:** 2026-12-19  
**Scope:** Macro Allocator (`ppo_macro_wf_early`) only  
**Promotion decision:** `owner_override_experimental_paper`  
**Underlying research gate decision:** `do_not_promote` (unchanged)

## Owner rationale

The PanicRadar product owner requested promotion of Macro Allocator as an
experimental paper strategy, citing its drawdown and signal-coverage advantage
relative to simple algorithms and Adaptive Core in the historical replay.

Recorded comparison context:

- Full-period replay (2016-05-26 → 2026-12-17): Macro Allocator final value
  ~$157k vs Adaptive Core ~$102k; Sharpe 1.10 vs 1.06.
- Locked test period (2024-01-01 → 2026-12-17): Macro Allocator max drawdown
  ~-49.3% vs BTC comparator ~-63.2%; CAGR ~4.0% vs ~1.7%; Sharpe ~0.291 vs
  ~0.272 (ΔSharpe ~+0.019).
- The pre-registered research evaluator still reports `do_not_promote`: G1 and
  G4 fail and G2/G3/G5/G6 lack sufficient evidence. In particular, the required
  materiality margin is not met, only 37.5% of seeds beat the comparator in the
  locked test, and only 2 of 6 half-year folds were positive versus comparator.

## What this override does

- Labels Macro Allocator on `/portfolio` as **Experimental paper** and records
  override metadata plus the unchanged gate status in the generated catalog and
  provenance section.
- Keeps the complete research-gate status visible in the dashboard provenance.
- Permits positioning Macro Allocator as an experimental paper candidate for
  future paper tracking, subject to the separate operational activation gates.

## What this override does not do

- It does **not** change `evaluate_research_gates.py` results or claim that the
  pre-registered research gates passed.
- It does **not** claim validated performance, live signals, personalized advice,
  or investment advice; previews remain research-only and `noindex`.
- It does **not** activate the cron jobs, forward publication, or create any
  forward record. Operational activation remains disabled pending approved PIT
  inputs, checkpoint, price snapshot source, acknowledgements, alerting, backup/
  restore drill, and first eligible forward publication.
- It does not alter the historical replay JSON or mix paper/forward records into
  historical replay figures.

## Review and reversal

This is an explicit product-owner risk acceptance, not a research-gate pass. If a
future protocol amendment adds drawdown/risk-matched/signal-coverage criteria, the
gates should be re-run under a frozen version. The owner may also reverse this
override; reverting the catalog status and override record restores the prior
experimental-preview labeling without changing historical data. Any operational
activation still requires the separate gates in [PORTFOLIO_ROADMAP.md](PORTFOLIO_ROADMAP.md).
