# Guided-interface validation — 29 November 2026

Build: `2026.11.29-guided-planner`. Model baseline: `b2b071fd09b49d83a18562df640a8bb5585059c4`. This release adds UI guidance, independent reporting checks, commitment normalization, run records and solver diagnostics. The optimization objective and mathematical constraints are unchanged.

## Executed checks

- Python compilation of all changed application modules: passed.
- `python -m unittest test_planner -v`: **12 tests passed**. Covers the initial interface, missing custom uploads, invalid priorities, preservation of previous results after failure, unapplied-settings warning, saved-result restore, financial/rule audit checks, WAPE/MAPE including zero actuals, settings validation, file pairing, conflicting commitments and a tiny independently known optimum.
- Saved pilot: caps 25 and 16 each pass all **14 displayed calendar checks**, including unique weekly assignments, eligibility, commitments, slot limits, block lengths, Base gaps, funding, aggregate margins, revenue share, financial reconciliation and objective reconciliation.
- Fresh full sample solve: cap 25 **OPTIMAL**, objective **952025.7284817698**, search **36.3006 seconds**, relative bound gap **0.0000900439**; cap 16 **OPTIMAL**, objective **941335.4436654851**, search **1.3328 seconds**, gap **0**; cap 8 **INFEASIBLE**. Both usable calendars pass all 14 independent checks. An OPTIMAL status is interpreted under solver tolerances; it need not mean an exact zero numerical gap.
- The chronological split is **137 earlier training weeks** and **19 later validation weeks**, with **152 validation rows**, from 2025-08-18 through 2025-12-22.
- Saved validation data recalculation: LightGBM WAPE **9.6962%**, MAPE on positive actuals **9.4014%**; baseline WAPE **17.89%** (rounded). Metrics describe synthetic data, not measured production accuracy.

- Fresh custom-file path: uploaded the pilot CSV content with one identical duplicate lock; cap 16 returned OPTIMAL, commitments normalized to 48 unique assignments, and all 14 independent checks passed.

## Limits of this evidence

These are development checks, not a completed team acceptance register for all 30 Notion test cases. The stress test, real-business rollout, stock availability and business uplift are not validated here. The independently displayed checks do not reconstruct the demand interpolation; its constraints are part of the solver model. No guarantee is made that runtime or exact calendars repeat across hardware, package versions or tied optima.

The original saved pilot remains unchanged and explicitly labelled. Its cap-25 status is feasible/unproven, cap 16 is optimal and cap 8 is infeasible. Historical solver bounds and timings are not invented for these saved results.

## Reproduce

Install `requirements.txt`; run `python -m unittest test_planner -v`. For a new end-to-end sample solve, choose Explore sample business with documented default settings and Generate promotion plans. Download the run-record JSON and individual calendar-check CSVs. Record the GitHub commit and deployment build alongside any team acceptance evidence.
