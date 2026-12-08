# wind-forecast-agent

**Can a computer predict how much electricity Britain's wind farms will make tomorrow, using only information it really had the day before? And can an AI assistant spot mistakes hidden in the data?**

This page has two parts. **[Explained simply](#explained-simply)** needs no background: everything is defined as it comes up, and there is a [glossary](#glossary) at the end of that part. **[Details](#details-for-traders-and-data-scientists)** is for traders, quants and data scientists. Every number on the page is filled in automatically from the project's result files (see the note at the bottom).

**In one paragraph:**
- Our forecast misses by **{{mae_lgbm}} MW** an hour on average, about {{plain_miss_share}} of typical output.
- That is **{{plain_pers_pct}} smaller** than the miss from simply copying the value from two days earlier, and **{{plain_neso_pct}} smaller** than the official forecast from NESO (the organisation that runs Britain's electricity grid).
- But NESO's forecast is almost always too high by a similar amount. Once that habit is corrected, NESO's forecast is **as good as ours**.
- The AI assistant found **{{core_found_runs}} of {{core_total}}** obvious planted mistakes and **{{held_found_runs}} of {{held_total}}** harder ones in each of its {{n_runs}} attempts. It missed one kind every time, and in {{wrong_fix_run_count}} of {{n_runs}} attempts suggested a "fix" that would have deleted good data.

---

## Explained simply

### 1. The problem

A big share of Britain's electricity comes from wind farms, and **how much they make depends on the weather**. Electricity for tomorrow is bought and sold today, so the people trading it need a good guess of tomorrow's wind power. A better guess means better prices and fewer surprises.

Wind output is measured in **megawatts (MW)**: 1 MW is roughly enough for 1,000 homes at once, and 1 GW = 1,000 MW. Over the test period, Britain's metered wind farms produced **{{plain_mean_gw}} GW** on average, but it swings from almost nothing on a calm day to many times that in a storm. Our forecast's average miss is about {{plain_mae_gw}} GW.

### 2. The rule: no peeking

The easiest way to fool yourself with a forecast is to accidentally use information you would not have had at the time. Imagine "predicting" a football score after reading the newspaper. Here, the forecast for each day ("day D") is made at **12:00 the day before**, and it may only use information that existed by then:
- the weather forecast that came out that morning;
- wind power figures from at least 2 days earlier.

An automatic test checks every input against this rule, and it fails if anything arrives too late.

![Timeline: weather forecast at 08:00, our forecast made at 12:00 the day before, for the 24 hours of the next day](figures/timeline.png)

### 3. How the forecast works

The key ingredient is the **wind speed** forecast at 8 places around Britain where most wind farms are, 100 m above the ground where turbine blades turn. Faster wind means more power, but only up to a point. Around 13 m/s most turbines are already at full power, so extra wind adds little:

![Power curve: output rises steeply with wind speed, then flattens above about 13 m/s](figures/power_curve.png)

The forecasting method is **LightGBM**. It learns from thousands of past examples ("when the forecast said this wind, the farms made this much power") by building many small decision trees, each correcting the mistakes of the ones before. To test it fairly, it is only ever scored on months it has never seen. It is retrained each month on everything before that month, then scored on the month itself. This is called a **back-test**: {{bt_months}} months, from {{bt_first}} to {{bt_last}}.

### 4. How we score it

**Average miss (MAE).** For every hour we take the gap between the forecast and what really happened, ignore whether it was too high or too low, and average. Example: if we forecast 10,000 MW and 9,000 MW really happened, the miss is 1,000 MW. A smaller MAE is better.

**Skill.** Skill compares our average miss with a simpler forecast's miss: skill = 1 − (our miss ÷ their miss). For example, a skill of 0.5 would mean our average miss is half of theirs. A skill of 0 means equally good, and a negative skill means theirs is better.

Here is a **typical week**, {{week_start}} to {{week_end}}. It is the week whose error is the middle one of all {{full_weeks}} full test weeks, not a hand-picked good one. The black line is what really happened. That week:
- our forecast (blue) missed by {{week_mae_lgbm}} MW on average;
- NESO's (orange) missed by {{week_mae_neso}} MW;
- NESO's with its bias corrected missed by {{week_mae_neso_adj}} MW, so it beat ours that week.

Notice the orange line often sits above the black one:

![A typical week: actual wind generation compared with our forecast and NESO's forecast](figures/example_week.png)

### 5. The results in one picture

![Bar chart of the average miss of each forecast, in MW](figures/mae_by_forecast.png)

- **Copying the value from 2 days before** ("persistence") misses by {{mae_persistence}} MW. Ours misses by {{mae_lgbm}} MW, which is {{plain_pers_pct}} smaller. Weather changes fast, so old values are poor guides.
- **NESO's published forecast** misses by {{mae_neso}} MW, so ours is {{plain_neso_pct}} better. But NESO's forecast is **biased**: it is too high on most days, a bit like a bathroom scale that always reads 1 kg heavy. That is probably because some wind farms are paid to switch off when there is too much power (called **curtailment**), and NESO's forecast doesn't subtract that.
- **Correct NESO's bias** with a simple straight-line adjustment, and its miss drops to {{mae_neso_adj}} MW, about the same as ours. So, honestly: **our model matches the official forecast; it does not beat it.** Most of the apparent win came from NESO's habit of forecasting too high.
- **With perfect knowledge of the weather**, our miss would drop to {{mae_obs}} MW. That is impossible in real life, but it shows how much error comes from the weather forecast itself.

### 6. The AI data checker

Real data has mistakes: missing hours, duplicated days, stuck meters, impossible values. We built an **AI agent** with a large language model (Claude, by Anthropic), the same kind of AI as a chatbot. Here, "agent" means it decides for itself which checks to run.

It cannot change the data itself. It can only run seven simple checking tools and **suggest** fixes from a short safe list. Ordinary code then applies the fixes, so a confused AI cannot quietly damage the data.

To test it, we **planted 12 mistakes with known answers** in one month of real data:
- 10 obvious ones, such as a negative power value, a whole day typed in the wrong units, or a missing block of hours;
- 2 "held-out" ones that look believable on their own, such as power halved for 6 hours.

We ran it 3 times, because the AI does not give exactly the same answer every time. We compared it with a simple **rule checker** written by someone who knew the planted mistakes, so that comparison is not a fair contest.

![Grid of the 12 planted mistakes: the agent caught all but one of the 10 obvious ones in every run](figures/agent_faults.png)

- **What it did well:** it caught {{core_found_runs}} of the {{core_total}} obvious mistakes in every run, and the believable "copied block" mistake in {{copied_runs}} runs. It never invented a problem that wasn't there.
- **What it got wrong:**
  - It never noticed a weather station stuck at 0 m/s for a whole day. It checked that the values were "between 0 and 60", and 0 passes that test.
  - In {{wrong_fix_run_count}} of {{n_runs}} runs it suggested deleting a duplicated day, which would have deleted the original day as well. Once, it even wrote that this might happen and suggested it anyway.
- **On a month with no planted mistakes**, it raised {{clean_agent_flags}} alarms. On checking, {{clean_agent_real}} were real unusual events and {{clean_agent_false}} were **false alarms**, raised because the weather forecast, not the power data, was off.

### Glossary

| Term | Meaning |
|---|---|
| MW, GW | Megawatt, gigawatt: units of power. 1 GW = 1,000 MW |
| Capacity | The most the wind farms could produce if every turbine ran flat out |
| Capacity factor | Output ÷ capacity: how hard the fleet is working, from 0% to 100% |
| Day-ahead | Forecasting tomorrow, using only what is known today |
| Leakage | Accidentally using information from the future; makes a forecast look better than it really is |
| Persistence | The simplest forecast: "same as 2 days ago" |
| MAE | Mean absolute error: the average size of the miss, ignoring whether too high or too low |
| Skill | 1 − (our miss ÷ another forecast's miss). Above 0 means we are better |
| Bias | A forecast that is too high (or too low) on average, like a scale that always reads heavy |
| Curtailment | Wind farms being told to turn down output, usually when there is too much power for the grid |
| Back-test | Testing a forecast on past months it was not trained on, as if run in real time |
| 95% interval | The range the true skill very likely lies in. We get it by re-running the scoring many times on randomly re-picked days |
| NESO | National Energy System Operator, which runs Britain's electricity grid and publishes its own wind forecast |
| LLM, agent | Large language model (the AI behind chatbots); an agent is one that chooses its own steps and tools |
| False alarm | A warning about something that is actually fine |

---

# Details for traders and data scientists

{{bt_months}}-month back-test ({{bt_first}} to {{bt_last}}). LightGBM, using only weather forecasts issued before noon the day before, has MAE **{{mae_lgbm}} MW**. Its skill is **{{skill_neso}}** vs NESO as published, **{{skill_pers}}** vs persistence, and **{{skill_neso_adj}}** vs bias-adjusted NESO (statistically level). Brackets are 95% intervals from resampling whole days. The cleaning agent ({{agent_model}}, {{n_runs}} runs) found **{{core_found_runs}} of {{core_total}}** core and **{{held_found_runs}} of {{held_total}}** held-out faults per run, with **{{wrong_fix_runs}}** wrong fixes per run and **{{clean_agent_false}}** clean-month false alarms.

![Monthly skill of LightGBM vs persistence, NESO and bias-adjusted NESO](figures/monthly_skill.png)

*Skill = 1 − MAE_model ÷ MAE_reference. Above 0, LightGBM is better; below 0, the reference is better.*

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

## Data credits and licences

- **NESO Data Portal:** *Historic generation mix* and the *Day-ahead wind forecast* archive, used under the [NESO Open Data Licence v1.0](https://www.neso.energy/data-portal/neso-open-licence). Supported by National Energy SO Open Data.
- **Elexon BMRS:** `WINDFOR` (NESO's wind generation forecast), used under the [Licence to use BMRS open data](https://www.elexon.co.uk/bsc/data/balancing-mechanism-reporting-agent/copyright-licence-bmrs-data/). Contains BMRS data © Elexon Limited copyright and database right 2026. This project is not endorsed by Elexon.
- **Open-Meteo:** [Weather data by Open-Meteo.com](https://open-meteo.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/): ECMWF IFS single model runs and the historical weather archive. Changes made: hourly values at 8 points averaged and transformed into model features.
- **Capacity:** the `Capacity` field of NESO's day-ahead wind forecast archive (NESO licence above), lagged 7 days.

---

*Every number on this page is filled in by `make readme` (`src/windfc/report.py`) from files in `results/`. The specification, decision log and progress log are in [`CLAUDE.md`](CLAUDE.md).*
