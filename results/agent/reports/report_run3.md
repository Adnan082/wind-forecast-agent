# Data-quality report: GB wind table, January 2026

## What I checked
- **Timestamps:** gaps, duplicates, irregular days.
- **gen_wind_mw:** range (0–35,000 MW), flatlines (≥4 h), and the relationship with the mean forecast wind speed.
- **capacity_mw:** range (20,000–30,000 MW). Values run 23,730–23,798 MW, so it is clean.
- **Weather columns:** range 0–60 m/s for Hornsea, Dogger Bank and Highlands. No out-of-range values.

## Problems found and proposed fixes

**1. Generation unit error, 18 Jan 2026 (all 24 hours), issue range-12 / relationship-20**
- Values run 2.71–6.82 million MW. The level ratio against wind is about 1000×, which points to a kW/MW scaling error.
- Proposed: **drop** (fix-1). I did not rescale the values by 1/1000 because that method is not available here, and a rescaled day would still need checking.

**2. Negative generation, 10 Jan 02:00–04:00 (3 h), issue range-11**
- Values are −9,785 to −10,435 MW. Generation cannot be that negative.
- Proposed: **interpolate_linear** (fix-3). The gap is 3 h, which is within the limit.

**3. Implausible spike, 9 Jan 14:00 (1 h), issue range-10**
- Value is 71,394 MW. That is far above GB wind output and above the 23.8 GW capacity.
- Proposed: **interpolate_linear** (fix-2).

**4. Stuck meter, 7 Jan 08:00–19:00 (12 h), issue flatline-13**
- The value 14,757 MW repeats exactly for 12 hours. That is almost certainly a stuck or copied reading.
- Proposed: **drop** (fix-4). Interpolation is not allowed for runs longer than 3 h.

**5. Missing hours, 3 Jan 06:00–11:00 (6 h), issue gap-1**
- These timestamps are absent. The gap is longer than 3 h, so interpolation is not permitted.
- Proposed: **flag_only** (fix-5).

**6. Timestamp shift around midnight 14–15 Jan, issues gap-2 and gap-4**
- 14 Jan 00:00 is missing and 15 Jan 00:00 appears twice. This looks like a timestamp labelling error.
- Proposed: **flag_only** for both (fix-6, fix-8). I did not drop either copy because I cannot tell which one is correct.

**7. Duplicated day, 5 Jan (all 24 hours), issue gap-3**
- The day has 48 rows instead of 24, so every timestamp appears twice.
- Proposed: **flag_only** (fix-7). Each duplicate pair may hold different values, so I did not choose one.

**8. Missing forecast values, Hornsea 26 Jan 12:00–17:00 (6 h), issue gap-9**
- Proposed: **flag_only** (fix-9). The gap is too long to interpolate.

**9. Possible outage or curtailment, 2 Jan and 30 Jan, issues relationship-14 and relationship-24**
- Generation is far below what wind speed would suggest (level ratios about 0.45 and 0.34).
- Proposed: **flag_only** (fix-10, fix-11). These may be real outages or curtailment, so I did not remove them.

## Not proposed, for awareness
- **Weak wind–generation correlation on several days** (3, 12, 16, 24, 29 Jan and others). Most of these days have little wind variation, so a weak correlation is expected. I did not treat these as errors.
- **Jan 10 unexplained jump** (relationship-16). This is most likely caused by the negative values in item 2, which are already being fixed.
- **Jan 11 jump and Jan 21 lag** (relationship-17, relationship-21). Small and possibly real. Not proposed.
- **Row count.** The table has 762 rows, but a clean January has 744. The excess of 18 comes from the duplicated hours in items 6 and 7, plus the missing hours, so the row count will change once the timestamp issues are resolved.
- **Unresolved:** the timestamp issues (items 5–7) are flagged only. The training set will need a decision on how to handle them before use.
