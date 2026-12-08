# Data-quality report: GB wind table, January 2026

## Scope and summary
- 762 rows, 2026-01-01 00:00 to 2026-01-31 23:00 UTC. A complete hourly series would have 744 rows, so the table has about 18 extra rows, which comes from duplicated days.
- Main problems: a full day of generation values about 1000× too large, negative generation, a duplicated day, duplicated and missing timestamps, one impossible spike, a 12-hour flatline, and a 6-hour gap in one weather column.
- Capacity (23,730–23,798 MW) and all six weather columns (0–60 m/s range) are clean. I found no range problems there.

## Problems found

1. **Unit error, 2026-01-18 (all 24 hours), `gen_wind_mw` (range-12).** Values run from 2.71 million to 6.82 million, against a capacity of about 23,750 MW. The relationship check gives a generation-to-wind ratio of about 1011× for this day, and wind correlation is 0.92, so the shape is right and the scale is wrong by roughly 1000× (probably kW rather than MW). **Fix: drop** (fix-11). I did not rescale, because the correct conversion is unconfirmed.
2. **Negative generation, 2026-01-10 02:00–04:00 (range-11).** Values are −10,434 to −9,785 MW. Metered wind cannot be this negative. **Fix: interpolate_linear** across the 3-hour gap (fix-10). The relationship check also flags 2026-01-10 (relationship-16, weak correlation and a 2.0 jump), which is consistent with this. I treated it as the same issue and flagged it (fix-14).
3. **Impossible spike, 2026-01-09 14:00 (range-10).** Value 71,394 MW, about three times total capacity. **Fix: drop** (fix-9).
4. **Duplicated day, 2026-01-05 00:00–23:00 (gap-3).** All 24 timestamps appear twice (48 rows). **Fix: drop** the duplicate rows (fix-2). Please confirm the surviving copy is the right one.
5. **Duplicate timestamp, 2026-01-15 00:00 (gap-4).** **Fix: drop** the extra row (fix-3).
6. **Missing timestamp, 2026-01-14 00:00 (gap-2).** One hour absent. Linear interpolation was rejected because the issue is not tied to one column, so I flagged it (fix-19). It can be filled after the duplicate and missing-row problems are resolved.
7. **Missing hours, 2026-01-03 06:00–11:00 (gap-1).** Six hours absent, which is too long to interpolate safely. **Fix: flag_only** (fix-1).
8. **Irregular day counts (gap-5 to gap-8).** These are the knock-on effects of items 4–7 (2026-01-03, 05, 14, 15). **Fix: flag_only** for each (fix-4 to fix-7).
9. **Missing weather values, `wx_ws100_hornsea`, 2026-01-26 12:00–17:00 (gap-9).** Six hours null, too long to interpolate. **Fix: flag_only** (fix-8). The other weather columns are complete.
10. **Possible stuck meter, 2026-01-07 08:00–19:00 (flatline-13).** Generation is exactly 14,757 MW for 12 consecutive hours. This could be a stuck meter or a copied value, but a flat output is not impossible, so I flagged it without changing it (fix-12).

## Flagged for review, no change made
- **2026-01-02 (relationship-14):** generation is about 45% of what the wind implies. This could be curtailment or an outage, or a real weather-forecast error (fix-13).
- **2026-01-11 (relationship-17):** unexplained jump of about 0.66 relative to the usual pattern (fix-15).
- **2026-01-18 (relationship-20):** same day as item 1, flagged as corroboration (fix-16).
- **2026-01-29 (relationship-23):** strong negative correlation (−0.72) between generation and wind (fix-17).
- **2026-01-30 (relationship-24):** generation about 34% of what the wind implies, with high correlation (0.94). Possible curtailment or outage (fix-18).

## Checked and dismissed
- Weak or lagged generation-wind correlation on 2026-01-03, 12, 16, 21 and 24: these are low-wind or calm days or the knock-on effects of the timestamp problems, with no clear data fault. No fix proposed.

## Uncertainties
- The Jan 18 values may be kW rather than MW. I dropped the day rather than rescaling it, so the day is lost from training data.
- Whether the Jan 5 duplicate rows are exact copies or differ in value is not confirmed.
- Flagged items (the 6-hour gaps, the 12-hour flatline, and the 2026-01-02, 29 and 30 relationship flags) need a domain check on curtailment and metering before any decision.
- The Jan 14 missing row was not filled. Interpolation was rejected by the tool, so it stays as a flagged gap.

## Proposed fixes
| Issue | Method | Proposal |
|---|---|---|
| range-12 (Jan 18 unit error) | drop | fix-11 |
| range-11 (negative gen, Jan 10) | interpolate_linear | fix-10 |
| range-10 (spike, Jan 9 14:00) | drop | fix-9 |
| gap-3 (duplicate day, Jan 5) | drop | fix-2 |
| gap-4 (duplicate row, Jan 15) | drop | fix-3 |
| gap-2 (missing row, Jan 14) | flag_only | fix-19 |
| gap-1 (6h missing, Jan 3) | flag_only | fix-1 |
| gap-5 to gap-8 (irregular days) | flag_only | fix-4 to fix-7 |
| gap-9 (6h null weather, Hornsea) | flag_only | fix-8 |
| flatline-13 (12h flat, Jan 7) | flag_only | fix-12 |
| relationship-14, 16, 17, 20, 23, 24 | flag_only | fix-13 to fix-18 |
