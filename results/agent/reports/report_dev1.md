# Data-quality report: GB wind table, February 2025

## Scope
672 hourly rows, 2025-02-01 00:00 to 2025-02-28 23:00 UTC. Columns: gen_wind_mw, capacity_mw, and eight wx_ws100_* forecast wind-speed points.

## What I checked
- **Timestamps:** no missing, duplicated or off-hour timestamps, and no short or partial days.
- **Missing values:** none in any column (0% missing).
- **Ranges:** gen_wind_mw is within 0–30,000 MW (observed 1,830–16,365.5 MW). capacity_mw is within 20,000–30,000 MW (observed 22,052–22,164 MW, a plausible slow drift). All eight wind-speed columns are within 0–60 m/s.
- **Stuck values:** no flatlines of 4 or more consecutive identical generation hours.
- **Generation vs. wind:** I compared gen_wind_mw with the mean forecast wind speed day by day, and then with the Dogger Bank point alone.

## Problems found
1. **2025-02-26 (relationship-3, fix-1 flag_only).** Generation and mean wind speed correlate weakly (r = 0.14), and the largest unexplained hour-to-hour jump in the month is here (0.314). This day also fails the Dogger Bank check (relationship-8, r = −0.04, lagged, same 0.314 jump). Two independent wind points disagree with generation on this day, so it is the strongest candidate for a genuine data fault (for example a metering or aggregation problem), but the evidence is not conclusive.
2. **2025-02-04 (relationship-1, fix-2 flag_only).** Negative correlation (r = −0.57) with a 3-hour lag. The level is consistent with wind (ratio 1.02). This looks like a timing or lag mismatch or a weather-driven pattern, not a clear error.
3. **2025-02-10 (relationship-2, fix-3 flag_only).** Weak positive correlation (r = 0.35) with a −3 h lag, and generation runs about 10% above the wind-implied level. Also fails the Dogger Bank check (relationship-4). Possibly a timing offset or curtailment/export effects.

## Other flags I did not act on
- Single-site checks (Dogger Bank) flagged 2025-02-12, 13, 19 and 28 as well. Single points are a weak proxy for national wind, so these are expected to be noisy. 28 February (r = −0.67, level ratio 0.71) is worth a look alongside 26 February, but I did not propose a fix for it.

## Fixes proposed
- fix-1, fix-2, fix-3: all **flag_only**. No values were dropped or interpolated. Real data includes storms, calm spells, outages and curtailment, and I could not confirm any value as wrong. Dropping or interpolating would risk removing real signal, and there were no gaps of 3 hours or less that needed filling.

## Uncertainties
- The wx_ws100_mean column named in the relationship tool does not exist in the table, so the "mean" comparison was computed internally by the tool. I could not verify its composition.
- I could not tell whether the 26 February anomaly is a data error or real. Checking the source metering for that day is recommended before using it in training.
- The table is structurally clean (no gaps, no missing values, no stuck values, no range violations). Its main risk is the 26 February anomaly and the lag/timing mismatches on 4 and 10 February. I recommend resolving those before the table is used for model training.
