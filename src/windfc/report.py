"""Build README.md from docs/README.template.md and the generated files in results/ (§3.6).

    python -m windfc.report

The template holds the prose; every number and table comes from a file in results/ through the
`{{name}}` placeholders below, so no result is typed by hand. Unknown or unused placeholders fail.
"""

from __future__ import annotations

import re

import pandas as pd
import yaml

from windfc.data import ROOT

RES = ROOT / "results"
TEMPLATE = ROOT / "docs" / "README.template.md"
README = ROOT / "README.md"


def mw(x: float) -> str:
    return f"{x:,.0f}"


def sk(x: float) -> str:
    return f"{x:.2f}".replace("-", "−")


def interval(row: pd.Series) -> str:
    return f"{sk(row['skill'])} [{sk(row['ci95_low'])}, {sk(row['ci95_high'])}]"


def table(df: pd.DataFrame) -> str:
    """A Markdown table (no extra dependency)."""
    head = "| " + " | ".join(map(str, df.columns)) + " |"
    rule = "|" + "|".join("---" for _ in df.columns) + "|"
    body = ["| " + " | ".join(map(str, r)) + " |" for r in df.itertuples(index=False)]
    return "\n".join([head, rule, *body])


def backtest_values() -> dict[str, str]:
    bt = RES / "backtest"
    m = pd.read_csv(bt / "metrics_by_month.csv", index_col="month")
    months, total = m.drop(index="ALL"), m.loc["ALL"]
    si = pd.read_csv(bt / "skill_intervals.csv", index_col="reference")
    wm = pd.read_csv(bt / "weather_mode_comparison.csv")
    wb = pd.read_csv(bt / "by_wind_bucket.csv", index_col=0)
    bh = pd.read_csv(bt / "by_hour.csv", index_col="hour_utc")
    val = pd.read_csv(bt / "validation_grid.csv")
    n = len(months)

    v = {
        "bt_first": months.index[0],
        "bt_last": months.index[-1],
        "bt_months": str(n),
        "bt_hours": mw(total["hours"]),
        "bt_days": mw(si.loc["neso", "days"]),
        "resamples": mw(si.loc["neso", "resamples"]),
        "mean_actual": mw(total["mean_actual_mw"]),
        "val_best_mae": mw(val["val_mae_lgbm_mw"].min()),
        "val_grid_size": str(len(val)),
        "skill_pers": interval(si.loc["persistence"]),
        "skill_neso": interval(si.loc["neso"]),
        "skill_neso_adj": interval(si.loc["neso_adj"]),
        "skill_seasonal": interval(si.loc["seasonal"]),
        "months_beat_pers": str(int((months["skill_lgbm_vs_persistence"] > 0).sum())),
        "months_beat_neso": str(int((months["skill_lgbm_vs_neso"] > 0).sum())),
        "months_beat_neso_adj": str(int((months["skill_lgbm_vs_neso_adj"] > 0).sum())),
        "worst_neso_month": months["skill_lgbm_vs_neso"].idxmin(),
        "worst_neso_skill": sk(months["skill_lgbm_vs_neso"].min()),
    }
    for f in ("lgbm", "persistence", "seasonal", "neso", "neso_adj"):
        v[f"mae_{f}"] = mw(total[f"mae_{f}_mw"])

    obs = wm[wm["weather_mode"].str.contains("upper bound")].iloc[0]
    v["mae_obs"] = mw(obs["mae_lgbm_mw"])
    v["obs_gain"] = (
        f"{obs['mae_reduction_vs_forecast']:.0%} [{obs['ci95_low']:.0%}, {obs['ci95_high']:.0%}]"
    )

    top = wb.iloc[-1]
    v["top_bucket"] = f"{top['ws100_low_ms']:.1f}–{top['ws100_high_ms']:.1f} m/s"
    v["top_signed_lgbm"] = mw(top["signed_lgbm_mw"])
    v["top_signed_neso"] = mw(top["signed_neso_mw"])
    v["top_signed_neso_adj"] = mw(top["signed_neso_adj_mw"])
    v["worst_bucket_lgbm"] = (
        f"{wb.loc[wb['mae_lgbm_mw'].idxmax(), 'ws100_low_ms']:.1f}–"
        f"{wb.loc[wb['mae_lgbm_mw'].idxmax(), 'ws100_high_ms']:.1f} m/s"
    )
    v["hour0"] = mw(bh.loc[0, "mae_lgbm_mw"])
    v["hour23"] = mw(bh.loc[23, "mae_lgbm_mw"])
    v["hour_growth"] = f"{bh.loc[23, 'mae_lgbm_mw'] / bh.loc[0, 'mae_lgbm_mw'] - 1:.0%}"

    rows = m.reset_index()
    monthly = pd.DataFrame(
        {
            "Month": rows["month"],
            "Mean actual (MW)": rows["mean_actual_mw"].map(mw),
            "LightGBM": rows["mae_lgbm_mw"].map(mw),
            "Persistence": rows["mae_persistence_mw"].map(mw),
            "Seasonal": rows["mae_seasonal_mw"].map(mw),
            "NESO": rows["mae_neso_mw"].map(mw),
            "NESO adj.": rows["mae_neso_adj_mw"].map(mw),
            "Skill vs pers.": rows["skill_lgbm_vs_persistence"].map(sk),
            "Skill vs NESO": rows["skill_lgbm_vs_neso"].map(sk),
            "Skill vs NESO adj.": rows["skill_lgbm_vs_neso_adj"].map(sk),
        }
    )
    monthly.loc[monthly["Month"] == "ALL", "Month"] = "**All hours**"
    v["monthly_table"] = table(monthly)

    buckets = pd.DataFrame(
        {
            "Mean 100 m forecast wind (m/s)": [
                f"{a:.1f}–{b:.1f}"
                for a, b in zip(wb["ws100_low_ms"], wb["ws100_high_ms"], strict=True)
            ],
            "Hours": wb["hours"].map(mw),
            "Mean actual (MW)": wb["mean_actual_mw"].map(mw),
            "MAE LightGBM": wb["mae_lgbm_mw"].map(mw),
            "MAE NESO": wb["mae_neso_mw"].map(mw),
            "MAE NESO adj.": wb["mae_neso_adj_mw"].map(mw),
            "Signed LightGBM": wb["signed_lgbm_mw"].map(mw),
            "Signed NESO": wb["signed_neso_mw"].map(mw),
        }
    )
    v["bucket_table"] = table(buckets)
    return v


def agent_values() -> dict[str, str]:
    ag = RES / "agent"
    cfg = yaml.safe_load((ROOT / "configs" / "agent.yaml").read_text())
    scores = pd.read_csv(ag / "scores.csv")
    det = pd.read_csv(ag / "fault_detection.csv")
    review = pd.read_csv(ag / "clean_month_review.csv", dtype=str).fillna("")
    runs = scores[scores["source"].str.startswith("run")]
    rules = scores[~scores["source"].str.startswith("run")].iloc[0]

    def span(col: str) -> str:
        lo, hi = int(runs[col].min()), int(runs[col].max())
        return str(lo) if lo == hi else f"{lo}–{hi}"

    price = cfg["price_usd_per_mtok"]
    cost = (
        runs["input_tokens"].sum() * price["input"] + runs["output_tokens"].sum() * price["output"]
    ) / 1e6
    agent_rev = review[review["source"] == "agent"]
    v = {
        "agent_model": cfg["model_id"],
        "agent_effort": cfg["effort"],
        "eval_month": str(cfg["evaluation_month"]),
        "n_runs": str(len(runs)),
        "core_total": str(int(rules["core_total"])),
        "held_total": str(int(rules["held_out_total"])),
        "core_found_runs": span("core_found"),
        "held_found_runs": span("held_out_found"),
        "invented_runs": span("invented"),
        "wrong_fix_runs": span("wrong_fixes"),
        "rules_core": str(int(rules["core_found"])),
        "rules_held": str(int(rules["held_out_found"])),
        "rules_wrong": str(int(rules["wrong_fixes"])),
        "clean_agent_flags": str(len(agent_rev)),
        "clean_agent_false": str(int((agent_rev["label"] == "false alarm").sum())),
        "clean_agent_real": str(int((agent_rev["label"] == "real anomaly").sum())),
        "clean_rules_flags": str(int((review["source"] == "rules").sum())),
        "eval_cost_usd": f"{cost:.3f}",
        "eval_tokens_in": mw(runs["input_tokens"].sum()),
        "eval_tokens_out": mw(runs["output_tokens"].sum()),
    }
    shown = scores.assign(
        Source=scores["source"],
        Core=[
            f"{int(a)}/{int(b)}" for a, b in zip(scores.core_found, scores.core_total, strict=True)
        ],
        **{
            "Held-out": [
                f"{int(a)}/{int(b)}"
                for a, b in zip(scores.held_out_found, scores.held_out_total, strict=True)
            ]
        },
        Findings=scores["findings"],
        Invented=scores["invented"],
        **{
            "Wrong fixes": scores["wrong_fixes"],
            "Clean-month false alarms": scores["clean_month_false_alarms"],
        },
    )[
        [
            "Source",
            "Core",
            "Held-out",
            "Findings",
            "Invented",
            "Wrong fixes",
            "Clean-month false alarms",
        ]
    ]
    v["score_table"] = table(shown)

    rules_col = next(c for c in det.columns if c.startswith("rules"))
    fault_rows = pd.DataFrame(
        {
            "Fault": det["fault"],
            "Set": det["set"].str.replace("_", "-"),
            "What was injected": det["name"],
            "Agent runs that found it": det["agent_runs_found"],
            "Rules": det[rules_col],
        }
    )
    v["fault_table"] = table(fault_rows)
    return v


def render(template: str, values: dict[str, str]) -> str:
    keys = set(re.findall(r"\{\{(\w+)\}\}", template))
    missing, unused = keys - values.keys(), values.keys() - keys
    if missing or unused:
        raise KeyError(f"missing values: {sorted(missing)}; unused values: {sorted(unused)}")
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], template)


def explainer_values() -> dict[str, str]:
    """Numbers for the plain-English section, in everyday units (percentages, GW)."""
    bt = RES / "backtest"
    total = pd.read_csv(bt / "metrics_by_month.csv", index_col="month").loc["ALL"]
    week = pd.read_csv(bt / "example_week.csv").iloc[0]
    det = pd.read_csv(RES / "agent" / "fault_detection.csv", index_col="fault")
    scores = pd.read_csv(RES / "agent" / "scores.csv")
    runs = scores[scores["source"].str.startswith("run")]

    def smaller(ref: str) -> str:  # skill as "our average miss is X% smaller"
        return f"{1 - total['mae_lgbm_mw'] / total[f'mae_{ref}_mw']:.0%}"

    return {
        "plain_pers_pct": smaller("persistence"),
        "plain_neso_pct": smaller("neso"),
        "plain_miss_share": f"{total['mae_lgbm_mw'] / total['mean_actual_mw']:.0%}",
        "plain_mean_gw": f"{total['mean_actual_mw'] / 1000:.1f}",
        "plain_mae_gw": f"{total['mae_lgbm_mw'] / 1000:.1f}",
        "week_start": week["week_start"],
        "week_end": week["week_end"],
        "week_mae_lgbm": mw(week["mae_lgbm_mw"]),
        "week_mae_neso": mw(week["mae_neso_mw"]),
        "week_mae_neso_adj": mw(week["mae_neso_adj_mw"]),
        "full_weeks": str(int(week["full_weeks"])),
        "copied_runs": det.loc[det["name"].str.contains("copied"), "agent_runs_found"].iloc[0],
        "wrong_fix_run_count": str(int((runs["wrong_fixes"] > 0).sum())),
    }


def values() -> dict[str, str]:
    return backtest_values() | agent_values() | explainer_values()


def main() -> None:
    text = render(TEMPLATE.read_text(encoding="utf-8"), values())
    note = (
        "<!-- Generated by `make readme` from docs/README.template.md and results/. "
        "Do not edit. -->\n"
    )
    README.write_text(note + text, encoding="utf-8")
    print(f"wrote {README}")


if __name__ == "__main__":
    main()
