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

## Hosted verification

The guided interface was published in GitHub code commit `f7207a59cb2efe6dc4c55753cd3d7e06a3ef4e96` and verified on the existing Streamlit URL on 29 November 2026. Build `2026.11.29-guided-planner` is visible in the app. A fresh hosted cap-16 run completed at 2026-11-29T04:51:16+00:00 with OPTIMAL status, objective 941335.4436654851, search time 1.0050 seconds and zero relative bound gap. Its exported JSON was independently checked: all 14 calendar rules passed. Hosted packages: OR-Tools 9.15.6755, LightGBM 4.7.0, pandas 3.1.1 and NumPy 2.5.5.

Downloaded and read the live exports: the original cap-25 PepsiCo promotion list contains 16 promotion rows; the full calendar contains 96 rows across both owners. Verified the help/column-guide view, 8 MB uploader labels, missing-file guidance, unapplied-settings warning and restoration of saved examples. The app was left in sample mode with the original default comparisons.

Additional fixture runs passed: the documented TINY fixture matched independent enumeration (Base–Promotion–Promotion–Base, score 3725); the pressure fixture produced exactly 950 focal units in each week; controlled status probes returned calendars and invoked VerifySolution only for OPTIMAL/FEASIBLE. Controlled probes do not reproduce real timeout or unbounded search. These checks are separate from the 12 regression tests and do not establish a complete 30-case acceptance pass rate.

`PromoAI_Test_Support.zip` contains those executable fixtures, the acceptance-record template, and synthetic run evidence. Extract it and follow its README.

## Final interface refinement

At the user’s request, the Help & data guide tab was removed. The final interface has three tabs: Decision summary, Promotion calendar, and Forecast & rule checks. Essential field guidance and sample downloads remain beside the controls. The 12 regression tests passed again after this change; optimization mathematics are unchanged.
