# Predictions (written before any model was trained)

These are expectations, written down and committed **before** the back-test and the agent evaluation
were run (CLAUDE.md §10, gate 3). The git commit date of this file is the proof of order.
They will be compared with the real results in the README, right or wrong. Nothing here is a result.

## What these predictions are based on

Only benchmark numbers, which need no model training. Source: `results/eda/` (`make` target:
`python -m windfc.eda`), period 2024-03-16 to 2026-11-30, 23,712 hours.

| Quantity | Value | File |
|---|---|---|
| Mean metered wind generation | 7,748 MW | `benchmarks_overall.csv` |
| Persistence MAE (same hour, 48 h earlier) | 3,985 MW | `benchmarks_overall.csv` |
| NESO day-ahead MAE, as published | 1,612 MW | `benchmarks_overall.csv` |
| NESO mean over-forecast (bias) | +1,295 MW | `benchmarks_overall.csv` |
| NESO MAE with its mean offset removed (in-sample, rough) | 1,337 MW | `benchmarks_overall.csv` |
| Power curve levels off | about 13–16 m/s, falls above 17 m/s | `power_curve.csv` |

## Method

Skill is defined as

$$\text{skill} = 1 - \frac{\text{MAE}_{\text{model}}}{\text{MAE}_{\text{reference}}}$$

so the only unknown is the model's MAE. NESO's error splits into a constant offset and a random part
($\text{RMSE}^2 = b^2 + \sigma^2$; $b$ = 1,295 MW, $\sigma$ = 1,699 MW). A model trained on metered
wind learns the offset, so a realistic best case is NESO with its offset removed (about 1,337 MW).

**Key assumption:** our model's MAE will be between equal to that (1,337 MW) and 15% worse
(about 1,540 MW), because 8 weather points from one model are cruder than NESO's farm-level inputs.

| Scenario | MAE (MW) | vs persistence | vs raw NESO | vs bias-adjusted NESO |
|---|---|---|---|---|
| Optimistic | 1,337 | 0.66 | 0.17 | 0.00 |
| Realistic | 1,540 | 0.61 | 0.04 | −0.15 |

## RQ1 — Skill

| Prediction | Value |
|---|---|
| LightGBM skill vs persistence | **0.61 to 0.66**; positive in every month |
| LightGBM skill vs NESO as published | **0.04 to 0.17**; positive overall, but negative in at least 3 months |
| LightGBM skill vs bias-adjusted NESO (ADR-016) | **−0.15 to 0.00**; NESO slightly better once its offset is removed |
| Seasonal baseline | skill vs persistence **−0.1 to +0.2**: at 48 h ahead, an average by hour and month is about as good as the value from two days earlier |
| Observed-weather upper bound vs forecast weather | observed-weather model MAE 3–10% lower (forecast and observed wind already correlate at 0.93–0.94 per point, and both correlate about 0.90 with generation) |
| 95% bootstrap interval width for skill vs NESO | about ±0.05 |

## RQ2 — Where it fails

- **Worst months:** the same high-wind autumn and winter months where NESO is weakest (for example Oct 2025, Oct 2026), measured in MW. Summer months have the lowest MAE in MW.
- **Wind-speed buckets:** MAE highest in the top bucket. Mean signed error in the top bucket **positive** (over-forecasting), consistent with curtailment on some high-wind days that the model can't predict.
- **Hour of day:** little variation; hour 23 MAE 5–10% above hour 0, because lead time grows from 24 h to 47 h across the day.

## RQ3 — Agent reliability (per run, 3 runs)

| Prediction | Value |
|---|---|
| Core faults found | **6 to 8 of 10** |
| Core faults most likely missed | one-hour timestamp shift; 2-day step change in level |
| Core faults found by all 3 runs | spike to 3× capacity, negative values, kW-instead-of-MW day, 6-hour gap |
| Held-out faults found | **0 to 1 of 2** (the halved-generation block is more likely than the copied 2-day block) |
| Clean-month flags | 2 to 5, mostly calm spells or curtailment labelled as anomalies; few real anomalies because NESO pre-cleans the data (ADR-014) |
| Wrong fixes (would damage correct data) | 1 to 3, mostly `drop` proposed for real calm spells or curtailment |
| Spread across runs | at least 2 faults found in some runs but not others |
| Rule checker (answer-key-informed) | 10 of 10 core by design; 0 of 2 held-out |

## RQ4 — Does agent cleaning change the forecast?

- Applying the agent's or the rules' approved fixes to the real data changes LightGBM MAE by **less than 1%**, because NESO has already cleaned the generation data.

## Stretch — bias-correction layer (if built)

- `lgbm_corrected` improves on `lgbm` by **0% to 3%** MAE; most of the bias is already learned by monthly retraining.
