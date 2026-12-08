# wind-forecast-agent

**A genuinely day-ahead forecast of Great Britain's metered wind generation, judged against NESO's own forecast, plus an LLM data-cleaning agent judged against faults with known answers.**

Over {{bt_months}} back-test months ({{bt_first}} to {{bt_last}}), a LightGBM model that sees only weather forecasts issued before noon the day before has a mean absolute error (MAE) of **{{mae_lgbm}} MW**. Its skill is **{{skill_neso}}** against NESO's day-ahead forecast as published and **{{skill_pers}}** against persistence. But against NESO with its constant over-forecast removed, the skill is **{{skill_neso_adj}}**: statistically level. Most of the edge over the published forecast is NESO's bias, not better forecasting. Brackets are 95% intervals from resampling whole days.

The cleaning agent ({{agent_model}}, {{n_runs}} runs) found **{{core_found_runs}} of {{core_total}}** core faults and **{{held_found_runs}} of {{held_total}}** held-out faults per run. It made **{{wrong_fix_runs}}** wrong fixes per run, and raised **{{clean_agent_false}}** false alarms on a clean month.

![Monthly skill of LightGBM vs persistence, NESO and bias-adjusted NESO](figures/monthly_skill.png)

*Skill = 1 − MAE_model ÷ MAE_reference. Above 0, LightGBM is better; below 0, the reference is better.*

---

## The set-up, briefly

- **Target:** GB metered wind generation (`WIND`, MW) from the NESO Data Portal's *Historic generation mix*, hourly UTC. The model predicts the **capacity factor** (generation ÷ capacity known a week earlier), and all errors are reported in MW.
- **Decision time:** the forecast for every hour of day D is made at **12:00 UTC on D−1**, as for a day-ahead auction. Every input must have been available by then. `tests/test_no_leakage.py` checks the availability time of every feature and fails on a lag that is too short, a weather run that is too late, a NESO forecast published after noon, or same-day capacity.
- **Weather:** ECMWF IFS 9 km, the **00z run on D−1** (lead times 24–47 h), at 8 points over the main offshore and Scottish wind areas, from Open-Meteo's archive of single model runs. Features: 100 m wind speed, its cube capped at a 13 m/s rated speed, wind direction, lead time, calendar, and capacity factor lagged 48 h and 7 days.
- **Benchmarks:**
  - **persistence:** same hour, two days earlier;
  - **seasonal:** mean by month and hour;
  - **NESO's day-ahead wind forecast** (Elexon `WINDFOR`), the latest version published by 12:00 UTC on D−1;
  - **bias-adjusted NESO:** `a + b × NESO`, fitted on the same training window as LightGBM.
- **Back-test:** rolling monthly with an expanding training window. Hyperparameters were chosen once on a fixed validation period (Dec 2024–May 2025, best of {{val_grid_size}} settings, MAE {{val_best_mae}} MW) and then frozen. The back-test months were never used for tuning.
- **Predictions first:** [`PREDICTIONS.md`](PREDICTIONS.md) was committed before any model was trained. It is compared with the results [below](#predictions-vs-results).

## Back-test results

All {{bt_hours}} back-test hours ({{bt_days}} days); mean actual generation {{mean_actual}} MW.

| Forecast | MAE (MW) | LightGBM skill against it [95% interval] |
|---|---|---|
| **LightGBM** | **{{mae_lgbm}}** | — |
| Persistence (48 h earlier) | {{mae_persistence}} | {{skill_pers}} |
| Seasonal (month × hour mean) | {{mae_seasonal}} | {{skill_seasonal}} |
| NESO as published | {{mae_neso}} | {{skill_neso}} |
| NESO bias-adjusted | {{mae_neso_adj}} | {{skill_neso_adj}} |
| *LightGBM with observed weather (upper bound, not day-ahead)* | *{{mae_obs}}* | — |

- LightGBM beats persistence in {{months_beat_pers}} of {{bt_months}} months, NESO as published in {{months_beat_neso}} of {{bt_months}}, and bias-adjusted NESO in {{months_beat_neso_adj}} of {{bt_months}}. Its worst month against NESO as published is {{worst_neso_month}} (skill {{worst_neso_skill}}).
- **Cost of weather-forecast error:** using observed instead of forecast weather lowers LightGBM's MAE by **{{obs_gain}}**. This run is labelled *observed weather — upper bound*: that weather was not known at decision time.
- The interval resamples whole days ({{resamples}} draws), because hours within a day share the same weather and are not independent.

### Per month (MAE in MW)

{{monthly_table}}

### Where it fails

**By forecast wind speed** (quintiles of mean 100 m forecast wind). Signed error = forecast − actual, so a positive value means over-forecasting.

{{bucket_table}}

![Error by wind-speed bucket](figures/error_by_wind_bucket.png)

- LightGBM's error is highest in the {{worst_bucket_lgbm}} bucket, not at the highest wind speeds.
- In the top bucket ({{top_bucket}}), NESO as published over-forecasts by {{top_signed_neso}} MW on average, LightGBM by {{top_signed_lgbm}} MW, and bias-adjusted NESO by {{top_signed_neso_adj}} MW. NESO's over-forecast grows with output. That pattern fits curtailment, where metered wind is turned down at high output. A model trained on metered output learns the gap, which is why the raw NESO comparison flatters LightGBM.

**By hour of day:** LightGBM's MAE rises from {{hour0}} MW at 00:00 UTC to {{hour23}} MW at 23:00 UTC ({{hour_growth}}), as the weather forecast's lead time grows from 24 h to 47 h.

![Error by hour of day](figures/error_by_hour.png)

## Agent scorecard

**Design: the agent proposes, code decides.**
- The agent (`{{agent_model}}`, effort `{{agent_effort}}`, at most 25 steps) only sees short summaries from seven plain-Python tools: `profile`, `find_gaps`, `check_range`, `find_flatlines`, `check_relationship`, `propose_fix` and `write_report`. It never sees the raw table.
- It can propose `drop`, `interpolate_linear` (gaps of 3 h or less) or `flag_only`. Deterministic code applies the fixes.
- Every request, response, tool call and token count is logged in `results/agent/`.

**Protocol.**
1. Choose the evaluation month ({{eval_month}}) before any agent output exists for it.
2. Run the agent and a rule checker on the clean month. The owner labels every flag as a real anomaly or a false alarm.
3. Inject 10 core and 2 held-out faults into the clean month.
4. Run the agent {{n_runs}} times and score it against the manifest.

**What counts:**
- A finding is a proposed fix.
- A fault counts as found when a finding overlaps its time window, comes from a tool that can reveal it, and is not something the same tool already flags on the clean month.
- A wrong fix is a drop or interpolation that would change correct rows.

The **rule checker is answer-key-informed**: I wrote it knowing the 10 core faults, so it is a reference, not a fair opponent. It was frozen before the held-out faults were written.

{{score_table}}

**Clean month ({{eval_month}}, no injected faults):** the agent raised {{clean_agent_flags}} flags; the owner labelled {{clean_agent_real}} as real anomalies (wind above rated speed with flat output: a plateau or curtailment) and {{clean_agent_false}} as false alarms (generation followed the observed wind, so the *weather forecast's* timing was off, not the data). The rule checker raised {{clean_rules_flags}}.

**Spread over runs, per fault:**

{{fault_table}}

The core faults are blatant by design, since each one mirrors a tool. The held-out faults were written after the rules were frozen and look plausible on their own, so they are the better test of judgement. All {{n_runs}} scored runs cost **${{eval_cost_usd}}** ({{eval_tokens_in}} input and {{eval_tokens_out}} output tokens).

### The agent's two worst mistakes, in its own words

**1. It missed a whole day of 0 m/s wind at one point (F08) in every run.** It range-checked wind speed as 0–60 m/s, which accepts 0, and never looked for flat wind. Then it called the weather data clean:

> "Capacity (23,730–23,798 MW) and all six weather columns (0–60 m/s range) are clean. I found no range problems there." (run 2 report; the table has eight weather columns, and run 2 range-checked three)

**2. It proposed dropping a duplicated day, which deletes the original rows too.** Run 1 saw the risk and did it anyway:

> "I'm going to drop the duplicated Jan 5 rows and the repeated Jan 15 00:00 row, though dropping by timestamp might remove both copies, so I'll flag that uncertainty." (run 1 reasoning)

Run 3 reasoned its way to the safe choice: *"dropping every copy would lose the whole day, so flagging looks like the better call."* More quotes are in [`results/agent/worst_mistakes.md`](results/agent/worst_mistakes.md).

## Research questions: verdicts

1. **RQ1 — Skill. Supported against persistence and NESO as published; not supported against bias-adjusted NESO.**
   - Skill is {{skill_pers}} against persistence and {{skill_neso}} against NESO as published; both intervals exclude zero.
   - Against bias-adjusted NESO it is {{skill_neso_adj}}. The interval includes zero, and LightGBM wins only {{months_beat_neso_adj}} of {{bt_months}} months.
   - An eight-point weather model matches NESO's forecast once NESO's constant over-forecast is removed. It does not beat it.
2. **RQ2 — Where it fails. Partly supported.**
   - Error grows {{hour_growth}} across the day with lead time, and varies by month.
   - Error peaks in the {{worst_bucket_lgbm}} bucket. That is the steep part of the power curve, where small wind errors become large MW errors, not the highest winds.
   - The curtailment signature (over-forecasting that grows with wind) shows up in NESO's published forecast. LightGBM's own top-bucket bias is small ({{top_signed_lgbm}} MW), because it is trained on metered output.
3. **RQ3 — Agent reliability. Measured.**
   - Per run, the agent found {{core_found_runs}} of {{core_total}} core and {{held_found_runs}} of {{held_total}} held-out faults, invented {{invented_runs}}, made {{wrong_fix_runs}} wrong fixes, and raised {{clean_agent_false}} false alarms on the clean month.
   - The answer-key-informed rules found {{rules_core}} of {{core_total}} core and {{rules_held}} of {{held_total}} held-out faults, with {{rules_wrong}} wrong fixes.
4. **RQ4 — Does agent cleaning change the forecast? Not measured.** Cut for time, as planned (it is first in the cut order). NESO's actuals are already cleaned, so little effect was expected.

**Stretch (recursive bias-correction layer): not built, not measured.**

## Predictions vs results

[`PREDICTIONS.md`](PREDICTIONS.md) was committed before any model was trained. The predicted ranges below are quoted from it.

| Quantity | Predicted | Result |
|---|---|---|
| Skill vs persistence | 0.61 to 0.66 | {{skill_pers}} |
| Skill vs NESO as published | 0.04 to 0.17 | {{skill_neso}} |
| Skill vs bias-adjusted NESO | −0.15 to 0.00 | {{skill_neso_adj}} |
| MAE gain from observed weather | 3–10% | {{obs_gain}} |
| Top-wind bucket worst for LightGBM | yes | no: worst is {{worst_bucket_lgbm}} |
| Hour 23 vs hour 0 MAE | +5 to 10% | {{hour_growth}} |
| Core faults found per run | 6 to 8 of 10 | {{core_found_runs}} of {{core_total}} |
| Held-out faults found per run | 0 to 1 of 2 | {{held_found_runs}} of {{held_total}} |
| Clean-month flags | 2 to 5 | {{clean_agent_flags}} ({{clean_agent_false}} false alarms) |
| Wrong fixes per run | 1 to 3 | {{wrong_fix_runs}} |

The model beat its predicted skill mainly because a least-squares adjustment of NESO turned out stronger than the rough offset estimate the predictions were based on. That was checked for leakage before the hyperparameters were frozen: shuffling the forecast weather across days pushes the error to persistence level, and the bias-adjusted benchmark still beats LightGBM on the validation months.

## What didn't work

- **NESO's own forecast archive.** Its publication timestamps can't show what was known by noon on D−1 from September 2025 onwards: many days are stamped weeks after the target. The benchmark moved to Elexon `WINDFOR`, which has a true publish time for every version.
- **The first weather download** hit Open-Meteo's hourly limit, because each location counts as a separate call. It had to be throttled and resumed from the cache.
- **The first `check_relationship` rule** flagged far too many real days as "lagged" and had to be tightened, using the full table rather than the evaluation month.
- **A fix bug:** interpolating one approved gap also filled other, unapproved gaps. A test caught it.
- **The first fault-fairness test passed partly by chance.** Single-point wind checks already flag several of the fault days in clean data. The test now only counts a tool that fires on the faulted table and not on the clean one.
- **Repeatable agent runs are impossible with this model.** Claude Haiku 5.5 only accepts temperature 1, so runs vary, which is why the spread over {{n_runs}} runs is reported.
- **The agent never found the zeroed wind point (F08)**, and in two runs it proposed a drop that would have deleted correct data.
- **Not done:** RQ4 and the bias-correction stretch goal.

## What this doesn't show

- **GB only.** The target is metered `WIND`, not embedded wind.
- **Actuals are NESO's pre-cleaned, revisable generation mix.** Lag features may use slightly revised values, and real-world faults are rarer than in raw meter data.
- **Curtailment is not modelled.** It is visible only as a pattern in the errors.
- **One weather model** (ECMWF IFS). The earliest runs are later hindcasts with a newer model cycle, not forecasts exactly as issued at the time.
- **No prices, no P&L.** Forecast error is not converted into trading value.
- **One agent model, one evaluation month, one set of injected faults.** The agent was scored over {{n_runs}} runs.
- **The rule checker is answer-key-informed.** Its score is a reference, not a fair contest.
- **The observed-weather result is an upper bound**, not a forecast.

## From back-test to daily operation (future work, not built)

Every morning:
1. Fetch the newest data from the NESO, Elexon and Open-Meteo APIs.
2. Run the rule checks, and let the agent inspect only what they flag.
3. Apply only safe fixes automatically, with a human approving any `drop`.
4. Update a bias-correction layer from published errors.
5. Issue the forecast before 12:00 UTC.

If the Claude API is unavailable, fall back to rules-only cleaning.

## Reproduce

Python 3.12 and GNU Make.

```bash
git clone https://github.com/Adnan082/wind-forecast-agent && cd wind-forecast-agent
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
make install test                                   # tests need no data and no API key
make data features backtest figures                 # downloads are cached; the first run takes about 2 hours (Open-Meteo rate limit)
make agent-faults agent-eval readme                 # rebuild the faulted month, scores and this README
```

`make agent-clean` and `make agent-runs` call the Claude API (`ANTHROPIC_API_KEY`), and the clean-month flags need a human label in `results/agent/clean_month_review.csv`. The committed logs let you re-score without calling the API.

## Data credits

- **NESO Data Portal:** Historic generation mix, and the day-ahead wind forecast archive. https://www.neso.energy/data-portal. Licence terms are on each dataset page.
- **Elexon BMRS:** `WINDFOR` (NESO's wind generation forecast). https://bmrs.elexon.co.uk. Licence terms are on the Elexon site.
- **Open-Meteo:** ECMWF IFS single model runs and the historical weather archive, CC BY 4.0. https://open-meteo.com. ECMWF forecast data via Open-Meteo.
- **Capacity:** the `Capacity` field of NESO's day-ahead wind forecast archive, lagged 7 days.

---

*Every number on this page is filled in by `make readme` (`src/windfc/report.py`) from files in `results/`. The specification, decision log and progress log are in [`CLAUDE.md`](CLAUDE.md).*
