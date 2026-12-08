# CLAUDE.md — wind-forecast-agent

> Working specification for this repository. Read this file in full at the start of every session.
> It is the single source of truth for the problem, scope, rules, measurement protocol and decisions.
> When a decision changes, update this file and the Decision Log (§14) in the same change.
> Anything marked *verify* is an expectation, not a fact, until §12 records the evidence.

**Spec version 2.1 (2026-12-07).** Changes from v1 are recorded as ADR-005 to ADR-012 in §14. The owner
confirmed all of them on 2026-12-07 (ADR-012 as a stretch goal only).
v2.1 adds a stretch goal: a recursive bias-correction layer on top of LightGBM (§6, ADR-012).

---

## 1. The problem

**In one sentence:** build a genuinely day-ahead forecast of Great Britain's wind power generation, using only weather forecasts that existed at decision time, and judge it against the system operator's own forecast. Also build an LLM agent that cleans the raw data, judged against faults whose answers are known *and* against the anomalies already present in real data.

**Why it matters.** Power prices in GB move with tomorrow's wind output, so a trading desk needs a wind forecast it can trust. The bar is not "better than yesterday's value". The bar is the forecast the whole market already sees: NESO's day-ahead wind forecast. The data is messy (missing half-hours, clock-change days, stuck meters, impossible values, curtailment), and LLMs are increasingly used to speed up cleaning. Both the forecast and the agent are only useful if they are **measured honestly**.

**What "done" looks like:**
1. A rolling monthly back-test with skill vs persistence **and vs NESO's day-ahead forecast**, per month, with 95% day-level bootstrap intervals.
2. An agent scorecard over 3 runs: injected faults found, missed and wrong-fixed; **false alarms on a clean month**; and results on **2 held-out faults**. Shown next to a rule-based checker, which is disclosed as answer-key-informed.
3. A README whose every number comes from a generated file in `results/`.
4. A repo anyone can clone and reproduce with `make` commands.

**Owner:** Adnan Haider Cheema (MSc Applied Data Science, BSc Physics).
**Purpose:** portfolio project for a Junior Data Scientist application at an energy trading firm.
**Time budget:** 2 working days. Scope is fixed to fit; anything not in §4 is out of scope. §10 has the cut order.

**Audience for the README:** traders, quants and data scientists. They care about leakage, back-test honesty, the strength of the benchmark, error by regime, and what an LLM gets wrong. Write for them. At the owner's request (2026-12-08) the README also opens with an "Explained simply" section for readers with no background (about 10th-grade level): plain words, pictures and a glossary, with every number still generated from `results/`.

---

## 2. Research questions

Each ends with **supported / partly supported / not supported / not measured**, plus the evidence. Null results are results.

1. **RQ1 — Skill.** Using only weather forecasts issued before the decision time, does LightGBM beat (a) persistence and (b) NESO's published day-ahead wind forecast for GB wind generation, and by how much?
2. **RQ2 — Where it fails.** How does error vary by month, by forecast wind-speed bucket and by hour of day? Is the error at high wind consistent with curtailment?
3. **RQ3 — Agent reliability.** Over 3 runs: how many of 10 core and 2 held-out injected faults does the agent find or miss? How many anomalies does it raise on a clean month? How many proposed fixes would damage correct data?
4. **RQ4 — Does agent cleaning change the forecast?** Run the agent and the rule checker on the full real dataset (no injected faults), apply each one's approved fixes, and back-test both. *(Cut first if behind.)*

---

## 3. Hard rules (non-negotiable)

1. **No leakage.** The forecast for day D (00:00–23:00 UTC) is made at **12:00 UTC on D−1**. Every input must have been available by then:
   - **Generation-derived** features: lags ≥ 36 hours relative to the target hour (use 48 h and 7 days), and the source data must have been *published* by 12:00 on D−1 (*verify* publication delay, record in §12).
   - **Weather** features (`wx_` prefix): taken from a single forecast model run initialised **at or before 00:00 UTC on D−1** (the 00z run, published well before noon). Lead times are therefore 24–47 h. Record the run time for every row in a `wx_run_time` column.
   - **NESO benchmark**: the latest NESO day-ahead forecast whose publication timestamp is **≤ 12:00 UTC on D−1**.
   - **Capacity**: the installed-capacity value known on D−1, never a later revision.
   - **Correction layer (stretch, §6)**: the bias used to correct the forecast for day D may only be updated with errors from days whose actual values were published by 12:00 UTC on D−1 (in practice, up to D−2).
   `tests/test_no_leakage.py` must fail if any feature, benchmark value or correction-layer update has an availability time after 12:00 UTC on D−1.
2. **Declared fallback, never mixed silently.** If forecast weather cannot be obtained (§4), the back-test may fall back to **observed** weather. Those results carry the label `observed weather — upper bound`, and are never presented as a day-ahead result or compared with NESO without that label.
3. **Never tune on the back-test months.** Hyperparameters are chosen once, on the fixed validation period (§12).
4. **Report per month, never only an average.** Overall skill gets a 95% bootstrap interval that **resamples days, not hours**.
5. **The agent never edits data directly.** It calls the tools in §7. Fixes are applied by deterministic code, only from the allowed list. Every message and tool call is logged.
6. **Every reported number comes from a generated file.** README tables and figures are built from `results/` and `figures/` only. Never type, estimate or recall a result. If a file is missing, run the make target or say it is missing.
7. **Report failures.** Anything that doesn't work goes in the README's "What didn't work" and the Progress Log. Never delete a failed run to tidy the story.
8. **Disclose benchmark design.** The rule checker is written by someone who knows the injected faults. Say so wherever its score is shown.
9. **Secrets stay out of git.** The API key is read from the environment (`ANTHROPIC_API_KEY`). `.env`, raw downloads and large data files are git-ignored.

---

## 4. Scope

### In scope (must ship)
- **Target:** GB wind generation from the NESO Data Portal "Historic generation mix" dataset, resampled to hourly UTC. The model predicts **capacity factor** (generation ÷ installed capacity known on D−1); results are converted back to MW for all reported errors. *Verify* on day 1: columns, units, and whether "wind" includes embedded (distribution-connected) wind.
- **Installed capacity:** a dated series of GB wind capacity (source in §12). If none can be built by the Day 1 data gate, predict MW directly, add a time-trend feature, and log the fallback.
- **Weather (primary):** Open-Meteo **Single Runs API**, ECMWF IFS HRES, 00z run of D−1, hourly wind speed at 100 m and 10 m and wind direction, for 6–10 fixed points near major GB wind areas (onshore Scotland, North Sea offshore). Coordinates in `configs/points.yaml`. *Verify* the archive start (expected March 2024), variable names and request budget on day 1. Cache every response in `data/raw/`.
- **Weather (comparison / fallback):** Open-Meteo historical archive (observed / reanalysis) for the same points, labelled as the upper bound.
- **Period:** from the first month with forecast weather available (expected March 2024) to the last full month (*verify*).
- **Models:**
  - persistence: same hour, 2 days earlier (the latest same-hour value known at noon on D−1);
  - seasonal: mean capacity factor by hour and month from the training window;
  - **NESO day-ahead forecast** (benchmark only, not a model we train), aligned like-for-like with the target (see §6);
  - LightGBM.
- **Back-test:** rolling monthly, expanding training window.
- **Agent:** tool-calling loop with the Anthropic API; seven tools (§7); max 25 steps; fixed temperature; 3 evaluation runs.
- **Fault benchmark:** 10 core faults + 2 held-out faults (§8), a clean-month false-alarm run, and a rule-based checker for comparison.

### Stretch (only if both days' gates pass early)
- **Recursive bias-correction layer** on top of LightGBM (§6, ADR-012). First stretch item to build.
- Capacity-weighted average of weather points, instead of a plain mean.
- LangChain version of the same agent, for comparison.
- Price-impact estimate from forecast errors.

### Out of scope
- Curtailment modelling (named as a confounder; analysed only through RQ2).
- Demand or price models, trading P&L.
- Deep learning forecasters.
- Letting the agent run arbitrary code.
- Paid data sources.
- Online models that update weights on every example (for example step-by-step neural networks); the stretch correction layer is the only online component.
- A live daily pipeline (scheduled downloads, daily agent runs, forecasts sent to users). Described in the README as future work only (§11).

---

## 5. Repository layout

```
wind-forecast-agent/
├── CLAUDE.md                 # this file
├── README.md                 # headline result and figure first
├── PREDICTIONS.md            # committed BEFORE the full back-test and agent eval
├── requirements.txt          # pinned versions
├── Makefile                  # data / features / backtest / agent-eval / figures / test / lint
├── configs/
│   ├── points.yaml           # weather coordinates (name, lat, lon)
│   ├── backtest.yaml         # periods, validation window, rated speed, model params, seed, weather mode
│   └── agent.yaml            # model ID, temperature, max steps, runs, allowed fix methods
├── src/windfc/
│   ├── data.py               # download + cache NESO, capacity, Open-Meteo; align to hourly UTC
│   ├── availability.py       # availability time for every input; used by features and leakage test
│   ├── features.py           # legal-lag features only
│   ├── baselines.py          # persistence, seasonal, NESO day-ahead alignment
│   ├── model.py              # LightGBM train / predict (capacity factor)
│   ├── correction.py         # stretch: recursive bias correction using only published errors
│   ├── backtest.py           # rolling monthly back-test, metrics, day-level bootstrap
│   ├── agent/
│   │   ├── tools.py          # the seven tools (§7), plain Python, no LLM
│   │   ├── loop.py           # tool-calling loop, step limit, logging
│   │   ├── faults.py         # inject 10 core + 2 held-out faults with a manifest of truth
│   │   ├── rules.py          # rule-based checker baseline
│   │   └── score.py          # compare findings to the manifest and the clean-month review
│   └── plots.py              # all figures, from results/ only
├── data/                     # git-ignored: raw/ (cached API responses) and interim/
├── results/
│   ├── backtest/             # per-month metrics CSV, predictions Parquet (git-ignored if large)
│   ├── agent/                # logs, fault_manifest.json, clean_month_review.csv, scores.csv, reports/
│   └── env.json              # package versions, Python, OS, date, model IDs
├── figures/
└── tests/
    ├── test_no_leakage.py    # every input's availability time ≤ 12:00 UTC on D−1
    ├── test_metrics.py
    ├── test_tools.py
    ├── test_faults.py
    └── test_alignment.py     # clock-change days, UTC alignment, no duplicate hours
```

---

## 6. Forecast protocol

**Features** (all available at 12:00 UTC on D−1, per §3.1):
- forecast wind speed at 100 m per point; its cube, with speed capped at a fixed **rated speed** (where turbines reach full output, about 12–13 m/s; value in `backtest.yaml`), because output stops rising above it;
- mean forecast 100 m wind speed across points;
- wind direction as sine and cosine;
- forecast lead time in hours (24–47);
- hour of day, day of week, month;
- capacity factor lagged 48 h and 7 days.

**NESO benchmark alignment.** Per ADR-013 the benchmark is Elexon `WINDFOR`, which is already hourly UTC in MW; take the latest version published ≤ 12:00 UTC on D−1. (The NESO Data Portal version is half-hourly and would be averaged to hourly UTC.) If NESO's forecast covers only transmission-connected wind but our target includes embedded wind (*verify*), either compare against the matching NESO measure or rescale with a documented factor. Write the choice into §12 and ADR-007 before any comparison is reported.

**Back-test:**
```
training period: first available month → start of validation
validation period: fixed, before the first back-test month (tune here only)
for each month M in the back-test period:
    train on all data before M
    predict every hour of M with legal inputs
    record per-hour errors for LightGBM, persistence, seasonal and NESO
```

**Metrics (all in MW after converting back from capacity factor):**
- MAE (MW); MAE ÷ mean generation;
- **skill vs persistence = 1 − MAE_model ÷ MAE_persistence**;
- **skill vs NESO = 1 − MAE_model ÷ MAE_NESO** (negative means NESO is better; report it either way).
- **skill vs bias-adjusted NESO** (ADR-016): same formula against `neso_adj = a + b × neso_fc`, where `a` and `b` are fitted by least squares of `WIND` on `neso_fc` over the same training window as LightGBM for that month (never on the month being tested). Reported next to raw skill vs NESO, never instead of it.

**Breakdowns:** by month; by forecast wind-speed bucket (quantiles of mean 100 m forecast speed); by hour of day. In the top wind-speed bucket, also report the mean signed error, because curtailment shows up as consistent over-forecasting.

**Interval:** 2,000 bootstrap resamples of **days**, fixed seed, for both skill scores.

**Weather-mode comparison:** if both weather sources were downloaded, run the back-test once with forecast weather (primary) and once with observed weather (upper bound). The difference is the cost of weather-forecast error. Report it as its own line, never in place of the primary result.

**Reproducibility:** seed everything (`numpy`, LightGBM `seed` and `deterministic=True`); record versions and model IDs in `results/env.json`.

### Stretch: recursive bias-correction layer (ADR-012)

**Idea.** LightGBM is retrained monthly, so it reacts slowly to drift (new wind farms, a new curtailment pattern, a seasonal bias). A small layer on top learns from the most recent *published* forecast errors and adjusts the next forecast. It **updates** a running bias; it never resets or retrains LightGBM.

**Rule.** For day D, only errors from days whose actuals were published by 12:00 UTC on D−1 may be used (normally up to D−2). The update runs once per day, in time order, inside the back-test loop.

**Method.** Exponentially weighted bias, in capacity-factor units:
```
bias_0 = 0
for each day D in time order:
    corrected_cf(D) = clip(lgbm_cf(D) − bias, 0, 1)
    if the actuals for D−2 are published by 12:00 UTC on D−1:
        err = mean over hours of (lgbm_cf(D−2) − actual_cf(D−2))
        bias = (1 − alpha) × bias + alpha × err
```
- `alpha` (how fast it adapts, between 0 and 1) is chosen **on the validation period only** from a small grid (for example 0.02, 0.05, 0.1, 0.2) and then frozen in `backtest.yaml`.
- The bias carries across month boundaries; it is not reset when LightGBM is retrained.
- An optional per-hour-of-day bias (24 values) may be tested only if the single bias helps, and only with the same validation-only rule.

**Evaluation.** Report as an extra forecast, `lgbm_corrected`, next to `lgbm`, in every per-month table, with skill vs persistence and vs NESO and day-level bootstrap intervals. If it does not improve on `lgbm`, report that; it is still a result.

**Not in scope:** Kalman filters, recursive least squares on feature weights, or any model that updates on every hour. Mention them in the README as possible next steps only.

---

## 7. Agent design

**Principle: the agent proposes, code decides.**

| Tool | Behaviour | Returns |
|------|-----------|---------|
| `profile(column)` | min, max, mean, % missing, count | JSON |
| `find_gaps()` | missing or duplicated hourly timestamps, irregular clock-change days | list of ranges |
| `check_range(column, low, high)` | rows outside a physical range | row indices + values (truncated) |
| `find_flatlines(column, min_hours)` | runs of identical values ≥ `min_hours` | list of ranges |
| `check_relationship(target, feature)` | daily correlation between generation and mean 100 m wind speed, plus the best-matching hourly lag per day; flags days where the usual relationship breaks | list of flagged days with the statistic |
| `propose_fix(issue_id, method)` | records a proposed fix; `method` ∈ {`drop`, `interpolate_linear` (gaps ≤ 3 h only), `flag_only`} | proposal id or a rejection reason |
| `write_report(markdown)` | saves the agent's EDA summary; ends the run | file path |

**Loop:**
- Send summaries, never the raw table, to the model (cost and context control).
- Fixed model ID and temperature from `agent.yaml`; both recorded in `env.json`.
- Stop at `write_report`, at 25 steps, or after the same tool call is repeated 3 times.
- Log every request, response, tool call, tool result and token usage to `results/agent/agent_log_run{n}.jsonl`.
- Tools return errors as data (for example "column not found"), never raise into the loop.
- CI uses a mocked client; no API calls in CI.

---

## 8. Agent evaluation protocol

**Pipeline order (important):** raw download → align to hourly UTC **without any cleaning** → clean-month review → inject faults → agent / rule checker → apply approved fixes → features. Faults are injected into the uncleaned aligned table, so cleaning steps can't silently remove them first.

1. **Choose the evaluation month** before looking at agent output, and record it in §12.
2. **Clean-month run (false-alarm baseline).** Run the agent once and the rule checker once on the chosen month *before* injection. The owner reviews every flag and labels it in `results/agent/clean_month_review.csv` as **real anomaly** (for example curtailment, an outage, a real calm spell) or **false alarm**. Real anomalies are added to the manifest as `natural`, so later findings that match them are not scored as invented.
3. **Inject faults.** `faults.py` writes the manifest of truth (`results/agent/fault_manifest.json`).
   **Core faults (10):**
   1. 6-hour gap
   2. duplicated day
   3. 12-hour flatline
   4. spike to 3× installed capacity
   5. negative values (3 hours)
   6. one-hour timestamp shift for a day
   7. one day in kW instead of MW (×1000)
   8. wind speed set to 0 at one point for a day while generation is high
   9. a missing weather point for 6 hours
   10. a sudden step change in level for 2 days (stuck offset)

   **Held-out faults (2)**, written *after* `rules.py` is frozen and not targeted by any rule:
   11. a 2-day block of generation copied from another week (values plausible, weather mismatched)
   12. generation halved for 6 hours (plausible values, broken wind relationship)
4. **Run the agent 3 times.** `score.py` labels each finding: **found**, **missed**, **natural** (matches a reviewed real anomaly), **invented** (matches nothing), **wrong fix** (a fix that would damage correct data). Core and held-out faults are scored separately.
5. **Run `rules.py`** on the same data and score it the same way. Label it "answer-key-informed" in every table.
6. **Report spread, not just totals.** For each fault, show how many of the 3 runs found it.
7. **Read the agent's reasoning on its two worst mistakes** and quote them in the README.

**Fairness test.** The manifest records which tool could reveal each fault. `test_faults.py` must show every fault (core and held-out) is detectable by **at least one tool**, and that `rules.py` finds all 10 core faults. The rule checker is not required to find the held-out faults; that is what they measure.

---

## 9. Engineering conventions

- Python 3.11 or 3.12, type hints, `ruff` (lint and format), `pytest`.
- Small, pure functions; no logic in notebooks.
- GitHub Actions: lint and tests on every push. No network or API calls in CI: mock the API and use tiny fixtures.
- Every download is cached; `make data` never re-downloads what is already cached.
- Every figure comes from `make figures`; no hand-edited figures.
- Figures: axes labelled with units (MW, m/s), colour-blind-safe palette, period and weather mode in the title.
- Plain-English writing: explain any trading or statistics term once, briefly.

**Required tests:** no leakage (availability times for features, NESO benchmark and capacity); known-answer MAE and both skill scores; each tool on hand-made data; each fault detectable by at least one tool; rule checker finds all core faults; UTC alignment on one spring and one autumn clock-change day.

**If the correction layer is built:** a known-answer test (a constant bias of +0.05 in the input is learned and removed); a leakage test that fails if the update for day D uses actuals from D−1 or D; a test that `alpha = 0` gives exactly the uncorrected LightGBM forecast.

---

## 10. Two-day plan and gates

| When | Work | Gate (must be true to move on) |
|------|------|--------------------------------|
| Day 1, 0:00–0:30 | Skeleton, requirements, Makefile, CI | `make test` runs |
| Day 1, 0:30–2:30 | Download + cache NESO generation, NESO day-ahead forecast, capacity, Open-Meteo single runs (and archive); align to hourly UTC | Aligned Parquet; alignment test passes; §12 data facts filled in; weather mode decided |
| Day 1, 2:30–3:00 | Quick EDA; write and commit `PREDICTIONS.md` (including skill vs NESO) | Predictions commit exists before any back-test result |
| Day 1, 3:00–4:00 | `availability.py`, features, leakage test | Leakage test passes, and fails on a deliberately bad lag and on a too-late weather run |
| Day 1, 4:00–6:00 | Baselines (incl. NESO), LightGBM, rolling back-test | Per-month metrics CSV with all four forecasts |
| Day 1, 6:00–8:00 | Bootstrap intervals, breakdowns, first figures | RQ1 and RQ2 answerable from files |
| Day 2, 0:00–1:45 | Agent tools + tests | All tool tests pass |
| Day 2, 1:45–3:00 | Tool-calling loop + logging | One full agent run writes a report and a log |
| Day 2, 3:00–3:45 | Clean-month run + owner review | `clean_month_review.csv` written |
| Day 2, 3:45–4:30 | Rule checker (frozen), then fault injector + manifest | Every fault detectable by ≥ 1 tool; rules find all 10 core |
| Day 2, 4:30–5:30 | 3 agent runs, scoring, read worst mistakes | `scores.csv` written |
| Day 2, 5:30–6:00 | RQ4 (optional) | Comparison table, or marked *not measured* |
| Day 2, 6:00–8:00 | README, fresh-clone check | Every README number traces to a file; clone → `make test` passes |

**Stretch timing:** start the correction layer only if the Day 1 gate "RQ1 and RQ2 answerable from files" passes with at least 1 hour spare, or after the Day 2 README gate. Budget: 1 hour including tests. If it isn't finished, mark it *not measured* and keep any partial code out of the reported results.

**If behind, cut in this order:** RQ4 → observed-weather comparison run → held-out faults → seasonal baseline → hour-of-day breakdown → bootstrap interval.
**Fallbacks (use, log, keep going):** forecast weather unavailable → observed weather with the upper-bound label; no capacity series → predict MW with a trend feature; NESO alignment unresolved → report NESO as "not like-for-like" with the reason.
**Never cut:** leakage test, persistence baseline, NESO benchmark (or its documented absence), per-month reporting, agent evaluation against known faults, clean-month false-alarm run.

---

## 11. README structure

1. One-sentence headline with the key numbers (skill vs NESO and vs persistence, with intervals; agent found/missed/false alarms).
2. Headline figure (monthly skill vs NESO and vs persistence).
3. Back-test table (per month, all four forecasts, plus `lgbm_corrected` if the stretch was built).
4. Agent scorecard (core, held-out, clean-month false alarms, spread over runs) + two quoted worst mistakes.
5. RQ verdicts.
6. What didn't work (at least two real items).
7. What this doesn't show: GB only; actuals come from NESO's pre-cleaned, revisable generation mix (ADR-014), so lag features may use slightly revised values; curtailment not modelled; single weather model (ECMWF); no price or P&L; one agent model; the rule checker is answer-key-informed; observed-weather results (if any) are an upper bound.
8. From back-test to daily operation (future work, not built): every morning, fetch the newest data from the NESO and Open-Meteo APIs; run rule checks, with the agent inspecting only what they flag; apply only safe fixes, with a human approving any `drop`; update the correction layer; forecast before 12:00 UTC; fall back to rules-only cleaning if the Claude API is unavailable.
9. Reproduce in five commands.
10. Data credits and licences (NESO, Open-Meteo, capacity source).

---

## 12. Pinned facts (fill in as discovered; never guess)

- NESO generation dataset: NESO Data Portal `historic-generation-mix`, resource `f93d1835-75bc-43e5-84ad-12472b180a98` (CSV `df_fuel_ckan.csv`), half-hourly from 2009-01-01, MW. `DATETIME` is **UTC** (both 2025 clock-change days have 48 rows). Wind is split into `WIND` (transmission-metered) and `WIND_EMB` (embedded, estimated). NESO states the data has "seasonal decomposition applied to correct missing or irregular data points" and "is subject to change due to a data cleansing process", so values are pre-cleaned and can be revised after first publication. (checked 2026-12-07)
- NESO publication delay for actual generation: near real time. On 2026-12-07 at about 18:20 local, the latest row was 17:00 UTC the same day, so D−2 is available by 12:00 on D−1. Revisions after first publication: not measured. (checked 2026-12-07)
- NESO day-ahead wind forecast, NESO Data Portal archive (resource `7524ec65-f782-4258-aaf8-5b926c17b966`): columns `Datetime_GMT, Date, Settlement_period, Capacity, Incentive_forecast, Forecast_Timestamp`, half-hourly MW, from 2018. Live file published daily at 09:00–09:15 clock time. **`Forecast_Timestamp` is not a reliable publication time from Sep 2025 onwards:** Jan 2024–Aug 2025 every target day is stamped D−1 (good); Sep 2025–May 2026 many days are stamped weeks to months after the target (backfilled); Jun 2026 onwards every day is stamped day D itself at about 08:45, and the archive holds no rows for D+1 although the live file does. (checked 2026-12-07; see ADR-013)
- Alternative benchmark source: Elexon BMRS `WINDFOR` (NESO's wind generation forecast), `https://data.elexon.co.uk/bmrs/api/v1/datasets/WINDFOR/stream`. Hourly, with a true `publishTime`, about 5 publications per day (for example 02:30, 04:30, 07:30, 09:30, 11:30 UTC in winter; one hour earlier in summer), each covering through about D+1 21:00 UTC. History confirmed back to 2024-03-01. Nov 2025 check (latest publication ≤ 12:00 UTC D−1, 720 hours): mean 12,072 MW vs `WIND` 11,018 MW and `WIND`+`WIND_EMB` 13,601 MW; correlation 0.888 with `WIND`, 0.912 with the total. Coverage is not yet settled from these numbers alone. (checked 2026-12-07)
- Aligned table (`data/interim/aligned.parquet`, built 2026-12-07): 23,760 hours (2024-03-16 to 2026-11-30), unique UTC index; every hour has 2 half-hours of generation (no gaps, consistent with NESO pre-cleaning); every `wx_run_time` = 00:00 UTC on D−1, leads 24–47 h; every `neso_publish_time` ≤ 12:00 UTC on D−1 (10:30 or 11:30 UTC for 99% of hours); only missing values: 10 m wind on 2026-06-24 (all points). Capacity factor `WIND`/capacity: max 0.789, never > 1. Forecast vs observed 100 m wind, hourly correlation per point 0.93–0.94; mean forecast wind vs `WIND` 0.898 (observed 0.905).
- `WINDFOR` vs `WIND` over the full period: `WINDFOR` above `WIND` in every quarter by 0.7–1.8 GW; MAE 1,612 MW vs `WIND`, 1,271 vs `WIND`+`WIND_EMB`. Bias by `WINDFOR` quintile rises from 9% (low) to 18% (high) of the forecast, which points to curtailment (metered output turned down at high wind) rather than missing embedded wind.
- `WINDFOR` vs NESO portal `Incentive_forecast` (hours where the portal is stamped D−1; 16,846 hours, 2024-03-16 to 2026-04-23): correlation 0.997, `WINDFOR` higher by 364 MW on average; MAE vs `WIND`: portal 1,341 MW, `WINDFOR` 1,606 MW. Same forecast family; `WINDFOR` is the weaker version.
- Coverage evidence: the NESO forecast `Capacity` (about 23.5 GW in late 2025) is above the maximum of `WIND` (18.4 GW, 2025Q4) and below `WIND` + `WIND_EMB` peaks (about 24 GW), consistent with the forecast covering metered (`WIND`) wind only. (checked 2026-12-07)
- Installed-capacity series, source and update frequency: the `Capacity` field of the NESO day-ahead wind forecast archive, daily median over the UTC date, taken from D−7 (ADR-015). It changes every few days.
  - candidate: the `Capacity` column of the NESO day-ahead forecast archive. Changes every few days (20,203 MW in Jan 2024 to 25,746 MW in Dec 2026) and sometimes falls, so it may be available rather than installed capacity. Same timestamp problem as above.
  - other candidates: NESO day-ahead BMU forecast capacity fields; DESNZ Energy Trends quarterly capacity
- Open-Meteo forecast weather: Single Runs API `https://single-runs-api.open-meteo.com/v1/forecast`, `models=ecmwf_ifs` (IFS HRES 9 km; grid-snaps coordinates, e.g. 57.5,−4.5 → 57.540,−4.442), `run=YYYY-MM-DDT00:00` (UTC initialisation), `hourly=wind_speed_100m,wind_speed_10m,wind_direction_100m`, `wind_speed_unit=ms`, comma-separated coordinates work in one request. Test (2026-12-07): run 2024-03-13T00:00 → "model run is not available"; 2024-03-15T00:00 and 2026-12-06T00:00 → full 72 h, no nulls. `ecmwf_ifs025` single runs only from 2026-04-02 (not usable). Docs: IFS HRES 9 km available "from March 14, 2024 (IFS Cycle 49R1 hindcasts)"; cycle 50R1 from 2026-05-12 06 UTC. **Caveat to disclose:** the early runs are later hindcasts with a newer model cycle, not the forecasts as issued at the time; they use no later observations but may be slightly more skilful than the forecast actually available then. When archiving switched from hindcast to live: not documented (not measured).
- Open-Meteo request budget (free, non-commercial): 600/min, 5,000/hour, 10,000/day, 300,000/month; requests with > 10 variables or > 2 weeks per location count as several calls; weighting of multi-location requests not documented. One request per run day (all points, 3 variables, ≤ 72 h) → about 1,000 requests for Mar 2024–Dec 2026.
- Open-Meteo observed weather (fallback/comparison): Historical Weather API `https://archive-api.open-meteo.com/v1/archive`, `start_date`/`end_date` (yyyy-mm-dd), same variable names; ECMWF IFS 9 km reanalysis from 2017, ERA5 from 1940. Not yet test-requested.
- Weather mode used for the headline result: **forecast** (Open-Meteo single runs, 00z on D−1, available for every day in the period). Observed (`obs_` columns) kept for the upper-bound comparison only.
- Weather points: 8 points, 6 offshore and 2 onshore Scotland, listed with reasons in `configs/points.yaml` (approximate cluster centres chosen by hand; snapped to the 9 km grid by Open-Meteo).
- Open-Meteo counts each location in a request as one call: 8 points × 624 requests hit the 5,000/hour limit on 2026-12-07. `data.py` now waits 6.5 s between Open-Meteo requests and 10 min on HTTP 429.
- Rated wind speed used: **13 m/s**. Mean forecast 100 m wind vs capacity factor levels off at about 13–16 m/s (CF ≈ 0.63–0.68) and falls above 17 m/s (`results/eda/power_curve.csv`).
- Leakage margins on the real table (`availability.py`, 2026-12-07): every feature and the NESO benchmark are available by 12:00 UTC on D−1. Smallest margins: NESO 30 min (11:30 UTC publications), weather 4 h (assuming the 00z run is available by 08:00 UTC), generation 10 h (48 h lag, assuming 2 h publication delay), capacity 5.5 days. Note: §3.1's "lags ≥ 36 h" is not enough on its own: with the hour's end and a 2 h publication delay, a 36 h lag is late for the 00:00 target hour (a test shows this). The 48 h and 7-day lags used are legal.
- Correction layer built? **No** (stretch goal, not built; reported as not measured). `alpha`: not chosen.
- Training period: from 2024-03-16, expanding monthly; validation period: 2024-12-01 to 2025-05-31 (tuning only); back-test period: 2025-06-01 to 2026-11-30, 18 months (ADR-017, `configs/backtest.yaml`).
- Agent evaluation month: **January 2026** (in the back-test period; chosen by the owner on 2026-12-08 before any agent output on it; `evaluation_month` in `configs/agent.yaml`). The agent's development run used Feb 2025, a validation month.
- Rule checker (`src/windfc/agent/rules.py`) frozen 2026-12-08, before the held-out faults were written. A finding = a proposed fix (any method), for both the agent and the rules.
- Agent model ID and temperature: `claude-haiku-5-5` (Claude Haiku 5.5, $0.10 / $0.50 per million input / output tokens for prompts up to 100K), temperature fixed at 1 (the API default; this model rejects any other value), effort `medium`, adaptive thinking with summarized reasoning logged. Development run on Feb 2025 (validation month, not an evaluation candidate): 5 steps, 21 tool calls, 21,677 input and 3,684 output tokens. (checked 2026-12-08; see ADR-018)
- API key note: the `ANTHROPIC_API_KEY` saved on the owner's machine has stray whitespace, which breaks the HTTP header; `loop.py` strips it. (2026-12-08)
- Python and key package versions: Python 3.12, packages pinned in `requirements.txt` (numpy 2.5.5, pandas 3.1.2, lightgbm 4.7.0, anthropic 2.17.0); the versions actually used are recorded in `results/env.json`.

---

## 13. Rules for the assistant working in this repo

- **Never commit or push.** The owner makes every commit and push. Read-only git (`status`, `diff`, `log`) is fine. When work is ready, list the files and suggest a commit message.
- **Never fabricate or estimate a result.** If something hasn't been measured, write `not measured`. Placeholders must be obviously placeholders (`TBD`, `X`).
- **Ask before:** spending money beyond small API test calls, changing scope (§4), changing the forecast time or availability rules (§3.1), or changing a metric definition.
- **When something surprises you** (beats NESO by a wide margin, agent finds 12/12 every time, a leakage test that passes too easily): stop, investigate, and record it in the Decision Log before continuing. A suspiciously good back-test means checking for leakage first, starting with weather run times.
- Prefer the smallest change that meets the gate. No new frameworks, services or dashboards.
- Keep code simple enough that the owner can explain every line in an interview. Comments explain *why*, not *what*.
- After each gate, append a 3–5 line plain-English summary to the Progress Log that the owner can say out loud.

---

## 14. Decision Log

| ID | Date | Status | Decision | Reason | Alternatives rejected |
|----|------|--------|----------|--------|-----------------------|
| ADR-001 | TBD | Accepted | Forecast made at 12:00 UTC on D−1; generation lags ≥ 36 h | Mirrors day-ahead trading; prevents leakage | Using the latest available value (leaks) |
| ADR-002 | 2026-12-07 | Superseded by ADR-005 | Observed weather as inputs, named as an upper bound | Believed archived forecasts were not freely available | — |
| ADR-003 | TBD | Accepted | Agent proposes, code applies fixes from an allowed list | LLMs make confident mistakes; keeps runs safe and scorable | Agent writing and running its own code |
| ADR-004 | TBD | Accepted | Bootstrap resamples days, not hours | Hours in one day share weather, so they are correlated | Hour-level resampling (falsely narrow intervals) |
| ADR-005 | 2026-12-07 | Accepted | Primary weather = Open-Meteo Single Runs, ECMWF IFS 00z run of D−1; observed weather kept as labelled fallback and comparison | Free archived forecasts exist, so a genuine day-ahead test is possible; removes the upper-bound caveat from the headline | Observed weather only (optimistic); stitched Historical Forecast API (mostly short lead times, still optimistic) |
| ADR-006 | 2026-12-07 | Accepted | Add NESO's published day-ahead wind forecast as a benchmark, using the version published by 12:00 on D−1 | Persistence is easy to beat; NESO's forecast is what the market already sees | Persistence only (RQ1 supported by construction) |
| ADR-007 | 2026-12-07 | Accepted | Compare with NESO only like-for-like (same wind coverage), or report the mismatch | Embedded vs transmission-connected coverage may differ | Comparing unlike quantities |
| ADR-008 | 2026-12-07 | Accepted | Predict capacity factor; report errors in MW. Fallback kept: predict MW with a trend feature if no capacity series can be built | GB wind capacity grows over time; an expanding window would under-predict later months | Raw MW target only |
| ADR-009 | 2026-12-07 | Accepted | Clean-month review before fault injection; real anomalies scored as `natural` | Real data has curtailment and outages; flagging them is not an "invention" | Assuming the evaluation month is clean |
| ADR-010 | 2026-12-07 | Accepted | Add 2 held-out faults, written after `rules.py` is frozen | Tests generalisation; core faults match the tools too closely | Core faults only |
| ADR-011 | 2026-12-07 | Accepted | Disclose the rule checker as answer-key-informed | Its author knows the faults, so it is a reference, not a peer | Presenting agent vs rules as a fair contest |
| ADR-012 | 2026-12-07 | Accepted (stretch only) | Add a recursive bias-correction layer on top of LightGBM, updated daily from published errors only, with `alpha` tuned on validation | Monthly retraining reacts slowly to drift; a running bias is cheap, explainable and testable for leakage | Daily full retraining (more compute, less to explain); Kalman filter / recursive least squares (more complex); online neural networks (out of scope) |
| ADR-013 | 2026-12-07 | Accepted | NESO benchmark = Elexon BMRS `WINDFOR` (NESO's wind generation forecast), using the latest publication with `publishTime` ≤ 12:00 UTC on D−1. Target column = `WIND` (metered), not `WIND` + `WIND_EMB`; coverage to be confirmed in the data gate | The NESO Data Portal archive's `Forecast_Timestamp` cannot show what was published by 12:00 UTC on D−1 from Sep 2025 onwards (§12); `WINDFOR` has a true publish time for every version | NESO archive limited to dates stamped D−1 (loses the most recent 15 months); NESO archive as is (unverifiable availability) |
| ADR-015 | 2026-12-07 | Accepted | Capacity for day D = the `Capacity` value in the NESO day-ahead forecast archive for D−7 (daily median over UTC date). Capacity factor = `WIND` ÷ that value | Only dated wind-capacity series found; a 7-day lag is stricter than "known on D−1" and absorbs the archive's timestamp doubts, while capacity moves slowly | DESNZ quarterly installed capacity (coarse, published with a long delay); MW target with trend (§10 fallback, kept in reserve). Caveat: the value sometimes falls, so it may be available rather than installed capacity |
| ADR-016 | 2026-12-07 | Accepted | Report skill vs NESO twice: vs `WINDFOR` as published (raw), and vs a bias-adjusted NESO (`a + b × neso_fc`, fitted on the training window only) | Both NESO forecasts sit 9–18% above metered `WIND`, rising with output (likely curtailment, §12). A model trained on `WIND` learns that gap, so raw skill mixes forecasting skill with predicting a different quantity; the adjusted line separates them | Raw only with a caveat (headline overstates the edge); portal forecast as a second benchmark (only partly verifiable) |
| ADR-017 | 2026-12-07 | Accepted | Split: validation Dec 2024–May 2025 (tuning only), back-test Jun 2025–Nov 2026 (18 months); expanding monthly window. LightGBM frozen at `regression`, 31 leaves, learning rate 0.03, 600 rounds (best of 24 on validation, `results/backtest/validation_grid.csv`; all 24 within 1,063–1,124 MW). Surprise investigated before freezing: validation MAE 1,063 MW was below the optimistic case in `PREDICTIONS.md` (1,337 MW). Checks: bias-adjusted NESO still beat LightGBM in all 6 validation months (988 MW, skill −0.08), so the low figure comes from the linear adjustment beating the rough in-sample offset estimate, not from LightGBM; shuffling forecast weather across days raised MAE from 1,076 to 4,859 MW (about persistence); mean forecast wind speed holds 85% of gain, generation lags under 1% each. No leakage found | Validation includes a winter; 18 back-test months cover every season at least once | Shorter back-test with summer-only validation |
| ADR-018 | 2026-12-08 | Accepted | Agent model = Claude Haiku 5.5 (`claude-haiku-5-5`); temperature fixed at the API default of 1 because the model rejects other values; effort `medium`; reasoning summaries logged | Spec asks for a small, low-cost model; Haiku 5.5 is the current one. A temperature of 0 is not available, so runs are not repeatable, which is why 3 runs and their spread are reported | Older Haiku 4.5 (accepts temperature 0, but 10x the price and a previous generation); a larger model (cost, and the spec asks for a small one) |
| ADR-019 | 2026-12-08 | Accepted | A tool counts as revealing a fault only if it fires on the fault's window in the faulted table and not on the same window in the clean table. The fairness test uses the mean-wind relationship check, not single-point checks | Surprise found while testing: on the clean Jan 2026 table, single-point `check_relationship` calls already flag the days of F07, F08, F10, F11 and F12 by chance (weak correlation; one location tracks national output poorly). The mean-wind check flags none of them on clean data and flags F07/F10/F11 (`level`) and F12 (`unexplained_jump`) once injected. The rules fire on no fault window in clean data. Scoring (gate 11) must allow for chance matches when the agent uses single-point checks | Any overlap counts (the first version: passed, but partly by coincidence) |
| ADR-014 | 2026-12-07 | Accepted | Keep the NESO generation mix as the target source and disclose that it is pre-cleaned by NESO and revisable | No scope change within the 2-day budget | Elexon `FUELHH` raw first-published outturn (better for "known on D−1" and the agent evaluation, but 30–45 min extra and a scope change) |

---

## 15. Progress Log

- TBD — Project specified (v1). Next: Day 1 gate 1.
- 2026-12-07 — Spec revised to v2: forecast weather instead of observed, NESO day-ahead benchmark, capacity-factor target, clean-month false-alarm run, held-out faults. ADR-005 to ADR-011 await owner confirmation. Next: confirm ADRs, then Day 1 gate 1.
- 2026-12-07 — Spec v2.1: added the recursive bias-correction layer as a stretch goal (ADR-012), with its own leakage rule and tests, and a "daily operation" future-work section for the README. Next: owner confirms or rejects ADR-012.
- 2026-12-07 — Owner confirmed ADR-005 to ADR-012 (ADR-012 as stretch only). Spec saved as `CLAUDE.md`; repo initialised. Next: Day 1 gate 1 (skeleton, `make test` runs).
- 2026-12-07 — Day 1 gate 1 (skeleton): repo layout, pinned requirements (Python 3.12), Makefile, GitHub Actions CI and a smoke test are in place. Lint and tests pass when run directly with the venv's Python. GNU Make 4.4.1 was then installed (winget `ezwinports.make`) and `make lint test` passes locally. Gate 1 passed. Next: Day 1 gate 2 (download and align data).
- 2026-12-07 — Day 1 gate 2 (data) passed. All four sources are downloaded, cached and aligned into one hourly UTC table of 990 days, with alignment tests for both clock-change days. Three surprises changed the plan: NESO's own forecast archive has unreliable publication times, so the benchmark is NESO's forecast as published on Elexon (`WINDFOR`); NESO's forecasts sit 9–18% above metered wind, most likely because of curtailment, so skill vs NESO is reported both raw and bias-adjusted; and the first weather runs are hindcasts from a newer ECMWF model, to be disclosed. What didn't work: the first download hit Open-Meteo's hourly limit and had to be throttled and resumed. Next: gate 3, `PREDICTIONS.md`.
- 2026-12-07 — Day 1 gate 3 passed: a benchmark-only overview (`results/eda/`) showed NESO's error is mostly a constant 1.3 GW over-forecast, and `PREDICTIONS.md` was committed (98d7e64) before any model was trained. It predicts skill of 0.61–0.66 vs persistence, 0.04–0.17 vs raw NESO and −0.15 to 0.00 vs bias-adjusted NESO.
- 2026-12-07 — Day 1 gate 4 passed: every feature declares where its data comes from, and `availability.py` computes when each value was first available. The leakage test checks every feature and the NESO benchmark against 12:00 UTC on D−1, checks the features really use the lags they declare, and fails as it should on a 24 h or 36 h lag, a 12z weather run, a NESO forecast published at 12:30 and same-day capacity. On the real data nothing is late; the tightest margin is NESO's 11:30 publication. Next: gate 5, baselines and the rolling back-test.
- 2026-12-07 — Day 1 gate 5 passed: LightGBM was tuned on 6 validation months only, frozen, then back-tested month by month over 18 months (Jun 2025–Nov 2026) next to persistence, seasonal, NESO as published and bias-adjusted NESO (`results/backtest/metrics_by_month.csv`). Before freezing, a validation score better than predicted was checked for leakage: shuffling the weather destroys the skill and adjusted NESO still wins, so nothing leaked. Pooled over all hours, LightGBM is much better than persistence and NESO as published, and about level with bias-adjusted NESO (9 months better, 9 worse). Intervals come next. Next: gate 6, bootstrap intervals, breakdowns and figures.
- 2026-12-07 — Day 1 gate 6 passed: 95% intervals from 2,000 resamples of whole days, error by wind-speed bucket and by hour, and three figures (`results/backtest/skill_intervals.csv`, `by_wind_bucket.csv`, `by_hour.csv`, `figures/`). RQ1 and RQ2 can now be answered from files. LightGBM is clearly better than persistence and than NESO as published, and statistically level with bias-adjusted NESO (the interval includes zero). Two things differ from `PREDICTIONS.md`: LightGBM's error is not highest at the top wind speeds and its over-forecast there is small, so the curtailment gap shows up in NESO's raw forecast rather than in our model; and error grows more across the day (about 18% from hour 0 to hour 23) than the 5–10% predicted. Not yet run: the observed-weather upper-bound comparison. Next: Day 2, agent tools.
- 2026-12-07 — Day 1 complete. Observed-weather upper-bound run added: same months and frozen settings, observed instead of forecast weather, results labelled "observed weather — upper bound" (`results/backtest/weather_mode_comparison.csv`). Knowing the weather perfectly would cut LightGBM's error by about 15% (95% day-bootstrap interval 12–18%), which is the cost of weather-forecast error. `PREDICTIONS.md` expected 3–10%, so weather-forecast error matters more than predicted. Next: Day 2, agent tools.
- 2026-12-08 — Day 2 gate 7 passed: the seven agent tools are plain Python, return short summaries and errors as data, and give every finding an issue ID the agent can propose a fix for. Fixes from the allowed list are applied only by `apply_proposals`. 20 tests on hand-made data cover every tool, including the faults they must catch. Measured on the real unfaulted data, the gap, range and flatline tools raise nothing; `check_relationship` flags 11.7% of days (median 3 per month), almost all forecast-weather timing misses, which is the realistic false-alarm background the clean-month review will label. Its first version flagged 28% of days as "lagged", so the lag rule was tightened; thresholds were set on the full table, not the evaluation month. Bug caught by a test: interpolating one approved gap also filled other, unapproved gaps; fixed. Next: gate 8, the tool-calling loop.
- 2026-12-08 — Day 2 gate 8 passed: the tool-calling loop (`src/windfc/agent/loop.py`) sends the model only table summaries, runs its tool calls through the toolbox, and stops at the report, at 25 steps, or after the same call three times. Every request, response, tool call, result and token count is logged to `results/agent/agent_log_<run>.jsonl`. 9 tests with a fake client cover each stop rule, errors returned as data, and the rule that proposals never change data; CI makes no API calls. One real development run on Feb 2025 (Claude Haiku 5.5, about $0.004) wrote a report and a log: no structural problems, three days flagged `flag_only` where generation and forecast wind disagree, with its uncertainty stated. Surprise: this model only accepts temperature 1, so runs cannot be made repeatable (ADR-018). Next: owner picks the evaluation month, then gate 9, the clean-month run.
- 2026-12-08 — Day 2 gate 9 passed: on the clean January 2026 table the frozen rule checker raised nothing and the agent raised 4 findings, all `flag_only` on days where generation and forecast wind disagree. The owner labelled them in `results/agent/clean_month_review.csv`: 12 and 24 Jan are real anomalies (wind above full-output speed, output flat: plateau or curtailment), 16 and 21 Jan are false alarms (generation follows the observed wind, so our weather forecast's timing was off). The agent would have changed no data. Before this run the agent's prompt was changed so that only issues it proposes a fix for count as findings, the same rule as for the rule checker.
- 2026-12-08 — Day 2 gate 10 passed: `faults.py` injects 10 core and 2 held-out faults into the clean January table, on separate days away from the reviewed ones, and writes `results/agent/fault_manifest.json` with each fault's window, column and the tools that can reveal it, plus the 2 real anomalies as `natural`. `test_faults.py` shows every fault is revealed by at least one tool and the frozen rules find all 10 core faults, on synthetic data in CI and on the real month locally. Surprise: the first version passed partly by chance, because single-point wind checks already flag five of the fault days on clean data, so the test now counts a tool only if it fires on the faulted table and not on the clean one (ADR-019). A deliberately weakened fault makes it fail. Next: gate 11, three agent runs and scoring.
- 2026-12-08 — Day 2 gate 11 passed: the agent ran 3 times on the faulted January table, and `score.py` scored each run and the frozen rules (`results/agent/scores.csv`, `fault_detection.csv`, `findings_scored.csv`). Each agent run found 9 of 10 core faults; held-out faults were found in 2, 2 and 1 runs (F11 3/3, F12 2/3); no finding was invented or matched only by chance; wrong fixes 2, 2 and 0. The rule checker (answer-key-informed) found all 10 core faults and, without a rule aimed at it, held-out F11 through its level rule, but missed F12. Every run missed F08 (a day of 0 m/s at one point): it range-checked wind with a lower bound of 0 and never looked for flat wind. Both runs' wrong fixes were `drop` on duplicated timestamps, which deletes the original rows too; run1's own reasoning named that risk and dropped anyway. Quotes in `results/agent/worst_mistakes.md`. Surprise checked before accepting: 9/10 is above `PREDICTIONS.md` (6–8), so every match was checked by hand; all come from the right tool for the right reason, none by chance; the core faults are blatant by design (ADR-010), and the held-out result is the more telling one. Also: in the clean month the agent proposed 4 forecast-timing days, but with obvious faults present it proposed none of them. Cost of all agent runs so far: under $0.05. Next: README (gate 13); RQ4 optional.
- 2026-12-08 — RQ4 cut by the owner (first in the cut order) and marked not measured; the bias-correction stretch goal was not built.
- 2026-12-08 — Day 2 gate 13 passed: `README.md` is generated by `make readme` (`src/windfc/report.py`) from `docs/README.template.md` and files in `results/` only. A test fails if any placeholder is missing or unused, or if the committed README differs from a fresh render. The README follows §11: headline with intervals, monthly figure and table, agent scorecard with spread and the two worst mistakes quoted from the logs, RQ verdicts, predictions vs results, what didn't work, limits, future daily operation, reproduce, credits. Fresh-clone check: a copy of only the files git ships, with no data and no API key, passes lint and 67 tests, and the 2 real-data tests skip. Still to check after pushing: the GitHub Actions run, which installs from `requirements.txt` in a clean environment.
- 2026-12-08 — README made readable for non-specialists, at the owner's request: a new "Explained simply" section at the top with five new generated figures (no-peeking timeline, power curve, a typical week, average miss per forecast, agent fault grid) and a glossary. The typical week is the one with the median weekly LightGBM error, not a hand-picked one, and that week bias-adjusted NESO beat LightGBM, which the text says. All numbers are placeholders filled from `results/`. An independent recheck confirmed the 29 earlier README numbers and the new plain-English ones from `predictions.parquet`. Data credits now use each licence's required wording: NESO Open Data Licence ("Supported by National Energy SO Open Data"), Elexon BMRS licence ("Contains BMRS data © Elexon Limited copyright and database right 2026", no endorsement) and Open-Meteo CC BY 4.0 with the changes made.
