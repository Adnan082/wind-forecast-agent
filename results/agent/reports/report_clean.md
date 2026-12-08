# Data-quality report: GB wind power, January 2026 (hourly)

## What I checked
- **Timestamps:** 744 rows, one per hour, no missing, duplicated or off-hour timestamps, no short days.
- **gen_wind_mw:** no missing values; range 1,711.5 to 17,755.5 MW, all within 0–30,000 MW and below capacity. No stuck runs of 3 or more hours.
- **capacity_mw:** no missing values; range 23,730 to 23,798 MW, all within 20,000–30,000 MW. It changes only slightly, which is plausible for a slowly growing fleet.
- **Weather columns (8 points):** all within 0–60 m/s and with no stuck runs of 4 or more hours. No missing values.
- **Generation vs. wind relationship:** checked day by day against the mean of the weather points. 27 of 31 days pass. Four days are flagged.

## Problems found
Four days where the usual wind–generation relationship breaks. I found no data-integrity errors.

| issue_id | Day (UTC) | Evidence | Proposed fix |
|---|---|---|---|
| relationship-1 | 2026-01-12 | Daily correlation −0.30, best lag +3 h, level ratio 0.93, max unexplained jump 0.05 | flag_only (fix-1) |
| relationship-2 | 2026-01-16 | Correlation 0.08, best lag −3 h, level ratio 1.02, max unexplained jump 0.19 | flag_only (fix-2) |
| relationship-3 | 2026-01-21 | Correlation 0.37, best lag −3 h, level ratio 1.01 | flag_only (fix-3) |
| relationship-4 | 2026-01-24 | Correlation −0.01, best lag −3 h, level ratio 1.06 | flag_only (fix-4) |

## Fixes proposed
- All four relationship issues: **flag_only**. Generation levels on these days are close to what the wind would normally give (ratios 0.93–1.06), and there are no stuck values or large single-hour jumps. The weak correlation most likely reflects forecast error, a timing offset or a short calm or stormy spell, not corrupt data. I did not drop or interpolate anything, because the values look real.

## Uncertainties
- These days could still hide a timing or curtailment problem that the summary statistics cannot show. Someone who knows the metered-data pipeline should look at them.
- The check uses a wind-speed mean across all points, not a per-farm model, so it can miss a problem confined to one region.
- I did not run a separate outlier test on capacity_mw beyond range and profile checks. Its slow variation looks plausible.
- The gaps check covers timestamps only, not value-level duplicates. I found no evidence of duplicated values.

Overall: the table is structurally clean (complete hourly index, no missing values, no out-of-range or stuck values). The only findings are four days of weak wind–generation agreement, which I flagged for review and did not alter.
