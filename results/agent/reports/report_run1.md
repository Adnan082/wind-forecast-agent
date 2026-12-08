# Data-quality report: GB wind table, January 2026

## Scope
762 rows, expected 744 hourly rows (2026-01-01 00:00 to 2026-01-31 23:00 UTC). Columns checked: gen_wind_mw, capacity_mw, and the wx_ws100 wind-speed columns (Hornsea and Dogger Bank checked for range; all points covered by the mean-based relationship check).

## Problems found and proposed fixes

**1. Duplicated timestamps (row count is 762, not 744)**
- **gap-3 (2026-01-05 00:00 to 23:00):** the whole day appears twice, 24 extra rows. **Proposed: drop** (fix-1).
- **gap-4 (2026-01-15 00:00):** one duplicated hour. **Proposed: drop** (fix-2).
- Caveat: I could not confirm whether the drop removes one copy or both. Check that each timestamp is present exactly once afterwards.

**2. Missing timestamps**
- **gap-1 (2026-01-03 06:00 to 11:00):** 6 hours absent. Too long for interpolation. **Proposed: flag_only** (fix-3).
- **gap-2 (2026-01-14 00:00):** 1 hour absent. **Proposed: flag_only** (fix-4). Interpolation would require creating rows, so I left it flagged.
- Days 2026-01-03, 05, 14 and 15 are irregular (gap-5 to gap-8); these are consequences of items 1 and 2.

**3. Impossible generation values**
- **range-12 (2026-01-18, all 24 hours):** values 2.71 to 6.82 million MW. This is about 1000 times the plausible level, which points to a kW/MW unit error. The relationship check agrees (level ratio ~1011, correlation 0.92). **Proposed: drop** (fix-8). I did not rescale, because the tools cannot apply a unit correction and the scale factor is an assumption.
- **range-10 (2026-01-09 14:00):** single value 71,394 MW, far above GB wind capacity (~23,750 MW). **Proposed: interpolate_linear** (fix-6), since it is a 1-hour isolated value.
- **range-11 (2026-01-10 02:00 to 04:00):** negative generation of about -9,800 to -10,400 MW, which is physically impossible. **Proposed: interpolate_linear** (fix-7), since it is 3 hours, within the limit. The relationship check also flags a jump on 2026-01-10 (relationship-16).

**4. Stuck meter**
- **flatline-13 (2026-01-07 08:00 to 19:00):** 12 hours at exactly 14,757 MW. This is likely a stuck or copied value. It is longer than 3 hours, so it cannot be interpolated. **Proposed: flag_only** (fix-9), since it may be real (a steady output is possible), but it should be reviewed.

**5. Missing weather data**
- **gap-9 (wx_ws100_hornsea, 2026-01-26 12:00 to 17:00):** 6 hours null. Too long to interpolate. **Proposed: flag_only** (fix-5).

**6. Generation-to-wind relationship breaks (flagged, not dropped)**
- **relationship-14 (2026-01-02):** generation about 45% of what the wind suggests. Could be outage or curtailment. **flag_only** (fix-10).
- **relationship-24 (2026-01-30):** generation about 34% of expected, with a strong correlation. Same treatment. **flag_only** (fix-13).
- **relationship-17 (2026-01-11):** an unexplained jump of 0.66 in the hourly relationship. **flag_only** (fix-12).
- relationship-20 (2026-01-18) is the same event as range-12 and is covered by fix-8.
- The remaining flags (2026-01-03, 12, 16, 21, 22, 29) are weak daily correlations on low-variance or calm days. I judged them normal behaviour and did not propose fixes. The check_relationship tool reports these as flagged, not as errors.

## Checked and fine
- capacity_mw: 23,730 to 23,798 MW, no out-of-range values.
- wx_ws100_hornsea and wx_ws100_dogger_bank: all values within 0 to 60 m/s (except the null block above).

## Uncertainties
- Whether the drop on duplicates removes both copies of a timestamp or only the extra ones (see item 1).
- The Jan 18 unit error is inferred from the ~1000x ratio; I have not confirmed the true values, so dropping was chosen over rescaling.
- The stuck-meter run (flatline-13) and the low-output days (relationship-14, relationship-24) may be real operational events and have been flagged rather than removed.
- The weather columns beyond Hornsea and Dogger Bank were not individually range-checked.
