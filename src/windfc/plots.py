"""All figures, built only from files in results/ (CLAUDE.md §3.6, §9). Run with `make figures`."""

from __future__ import annotations

import json

import matplotlib

matplotlib.use("Agg")  # files only, no window
import matplotlib.pyplot as plt
import pandas as pd

from windfc.data import ROOT

RESULTS = ROOT / "results" / "backtest"
FIGURES = ROOT / "figures"

# First three slots of a colour-blind-checked categorical palette; text stays in neutral inks.
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
WEATHER_MODE = "forecast weather (ECMWF 00z, D-1)"

plt.rcParams.update(
    {
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "axes.edgecolor": MUTED,
        "axes.labelcolor": TEXT,
        "axes.titlecolor": TEXT,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "font.size": 10,
        "legend.frameon": False,
        "axes.axisbelow": True,  # gridlines behind bars and lines
    }
)


def _label_ends(ax, x: float, items: list[tuple[str, float]], min_gap: float) -> None:
    """Direct labels at the right end of lines, nudged apart so they never overlap."""
    placed: list[float] = []
    for text, y in sorted(items, key=lambda t: t[1]):
        if placed and y - placed[-1] < min_gap:
            y = placed[-1] + min_gap
        placed.append(y)
        ax.annotate(
            text,
            (x, y),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            color=TEXT,
            fontsize=9,
            annotation_clip=False,
        )


def _period() -> str:
    p = json.loads((ROOT / "results" / "env.json").read_text())["backtest"]["periods"]["backtest"]
    return f"{p['start'][:7]} to {p['end'][:7]}"


def monthly_skill() -> None:
    m = pd.read_csv(RESULTS / "metrics_by_month.csv", index_col="month").drop("ALL")
    ci = pd.read_csv(RESULTS / "skill_intervals.csv").set_index("reference")
    series = [
        ("skill_lgbm_vs_persistence", "persistence", "vs persistence", BLUE, "o"),
        ("skill_lgbm_vs_neso", "neso", "vs NESO as published", ORANGE, "s"),
        ("skill_lgbm_vs_neso_adj", "neso_adj", "vs NESO bias-adjusted", AQUA, "^"),
    ]
    fig, ax = plt.subplots(figsize=(9, 4.8))
    x = range(len(m))
    ax.axhline(0, color=TEXT, linewidth=1)
    for col, ref, label, color, marker in series:
        r = ci.loc[ref]
        full = f"{label}: {r.skill:.2f} [{r.ci95_low:.2f}, {r.ci95_high:.2f}]"
        ax.plot(x, m[col], color=color, linewidth=2, marker=marker, markersize=6, label=full)
    _label_ends(ax, len(m) - 1, [(s[2], m[s[0]].iloc[-1]) for s in series], min_gap=0.06)
    ax.set_xticks(list(x), [f"{s[5:7]}/{s[2:4]}" for s in m.index], rotation=45, ha="right")
    ax.grid(axis="x", visible=False)
    ax.set_ylim(-0.85, 0.95)  # room under the lines for the legend
    ax.set_ylabel("LightGBM skill = 1 − MAE / MAE_reference")
    ax.set_xlabel("Back-test month (MM/YY)")
    ax.set_xlim(-0.5, len(m) + 3)
    ax.set_title(
        f"GB wind day-ahead: monthly skill of LightGBM\n{_period()}, {WEATHER_MODE}",
        loc="left",
    )
    ax.legend(
        title="Overall skill [95% day-bootstrap interval]",
        loc="lower left",
        fontsize=8,
        title_fontsize=8,
    )
    fig.text(
        0.01,
        0.01,
        "Above 0: LightGBM better. Below 0: the reference is better.",
        color=MUTED,
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(FIGURES / "monthly_skill.png", dpi=150)
    plt.close(fig)


def error_by_wind_bucket() -> None:
    b = pd.read_csv(RESULTS / "by_wind_bucket.csv", index_col=0)
    labels = [f"{lo:.1f}–{hi:.1f}" for lo, hi in zip(b.ws100_low_ms, b.ws100_high_ms, strict=True)]
    series = [
        ("lgbm", "LightGBM", BLUE),
        ("neso", "NESO as published", ORANGE),
        ("neso_adj", "NESO bias-adjusted", AQUA),
    ]
    fig, axes = plt.subplots(2, 1, figsize=(9, 6.5), sharex=True)
    width = 0.26
    for i, (key, label, color) in enumerate(series):
        pos = [j + (i - 1) * (width + 0.02) for j in range(len(b))]
        axes[0].bar(pos, b[f"mae_{key}_mw"], width, color=color, label=label)
        axes[1].bar(pos, b[f"signed_{key}_mw"], width, color=color, label=label)
    axes[0].set_ylabel("MAE (MW)")
    axes[0].set_title(
        f"Error by forecast wind speed (quintiles of mean 100 m forecast)\n"
        f"{_period()}, {WEATHER_MODE}",
        loc="left",
    )
    axes[0].legend(loc="upper left", fontsize=8)
    axes[1].axhline(0, color=TEXT, linewidth=1)
    axes[1].set_ylabel("Mean signed error (MW)\nforecast − actual")
    axes[1].set_xlabel("Mean forecast 100 m wind speed bucket (m/s)")
    axes[1].set_xticks(range(len(b)), labels)
    for a in axes:
        a.grid(axis="x", visible=False)  # vertical lines through the bars add nothing
    axes[1].text(
        0.01,
        0.95,
        "Above 0 = over-forecast (what curtailment would cause)",
        transform=axes[1].transAxes,
        color=MUTED,
        fontsize=8,
        va="top",
    )
    fig.tight_layout()
    fig.savefig(FIGURES / "error_by_wind_bucket.png", dpi=150)
    plt.close(fig)


def error_by_hour() -> None:
    h = pd.read_csv(RESULTS / "by_hour.csv", index_col="hour_utc")
    series = [
        ("lgbm", "LightGBM", BLUE, "o"),
        ("neso", "NESO as published", ORANGE, "s"),
        ("neso_adj", "NESO bias-adjusted", AQUA, "^"),
    ]
    fig, ax = plt.subplots(figsize=(9, 4.5))
    for key, label, color, marker in series:
        ax.plot(
            h.index,
            h[f"mae_{key}_mw"],
            color=color,
            linewidth=2,
            marker=marker,
            markersize=5,
            label=label,
        )
    _label_ends(ax, 23, [(s[1], h[f"mae_{s[0]}_mw"].iloc[-1]) for s in series], min_gap=120)
    ax.set_xlim(-0.5, 28.5)
    ax.set_xticks(range(0, 24, 3))
    ax.set_ylim(bottom=0)
    ax.set_xlabel("Hour of target day (UTC); forecast lead time = hour + 24 h")
    ax.set_ylabel("MAE (MW)")
    ax.set_title(f"Error by hour of day\n{_period()}, {WEATHER_MODE}", loc="left")
    ax.legend(loc="lower left", fontsize=8)
    fig.tight_layout()
    fig.savefig(FIGURES / "error_by_hour.png", dpi=150)
    plt.close(fig)


# ---- explainer figures for the plain-English part of the README --------------------------------

LIGHT_GREY = "#b3b3b3"


def typical_week(pred: pd.DataFrame) -> pd.DataFrame:
    """The full Monday-Sunday week whose LightGBM MAE is the median of all weeks: a typical
    week, not a flattering one. Returns one row of per-forecast MAEs for that week."""
    err = pred[["lgbm", "neso", "neso_adj", "persistence"]].sub(pred["actual"], axis=0).abs()
    week = pred.index.tz_convert(None).to_period("W-SUN")
    counts = err.groupby(week).size()
    weekly = err.groupby(week).mean()[counts == 168]
    median = weekly["lgbm"].median()
    pick = (weekly["lgbm"] - median).abs().idxmin()
    row = weekly.loc[[pick]].add_prefix("mae_").add_suffix("_mw").round(0)
    row.insert(0, "week_start", pick.start_time.strftime("%Y-%m-%d"))
    row.insert(1, "week_end", pick.end_time.strftime("%Y-%m-%d"))
    row["median_weekly_mae_lgbm_mw"] = round(median)
    row["full_weeks"] = len(weekly)
    return row.reset_index(drop=True)


def example_week() -> None:
    pred = pd.read_parquet(RESULTS / "predictions.parquet")
    row = typical_week(pred)
    row.to_csv(RESULTS / "example_week.csv", index=False)  # read by the README generator
    w = row.iloc[0]
    start = pd.Timestamp(w["week_start"], tz="UTC")
    p = pred[(pred.index >= start) & (pred.index < start + pd.Timedelta(days=7))]
    gw = 1000
    fig, ax = plt.subplots(figsize=(9, 4.6))
    ax.plot(p.index, p["actual"] / gw, color=TEXT, linewidth=2.6, label="What really happened")
    ax.plot(p.index, p["lgbm"] / gw, color=BLUE, linewidth=2, label="Our forecast (LightGBM)")
    ax.plot(p.index, p["neso"] / gw, color=ORANGE, linewidth=2, label="NESO's forecast")
    _label_ends(
        ax,
        p.index[-1],
        [
            ("What really happened", p["actual"].iloc[-1] / gw),
            ("Our forecast", p["lgbm"].iloc[-1] / gw),
            ("NESO's forecast", p["neso"].iloc[-1] / gw),
        ],
        min_gap=0.9,
    )
    ax.set_ylim(bottom=0)
    ax.set_xlim(p.index[0], p.index[-1] + pd.Timedelta(hours=40))
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%a %d %b"))
    ax.set_ylabel("Wind generation (GW = 1,000 MW)")
    ax.set_title(
        f"A typical week: {w['week_start']} to {w['week_end']} (hourly, UTC)\n"
        f"Average miss this week: ours {w['mae_lgbm_mw']:,.0f} MW, "
        f"NESO's {w['mae_neso_mw']:,.0f} MW",
        loc="left",
    )
    ax.legend(loc="upper left", fontsize=8, ncol=3)
    ax.grid(axis="x", visible=False)
    fig.text(
        0.01,
        0.01,
        "Picked as the week whose LightGBM error is the median of all "
        f"{int(w['full_weeks'])} full back-test weeks; {WEATHER_MODE}.",
        color=MUTED,
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(FIGURES / "example_week.png", dpi=150)
    plt.close(fig)


def power_curve() -> None:
    import yaml

    pc = pd.read_csv(ROOT / "results" / "eda" / "power_curve.csv")
    pc = pc[pc["hours"] >= 100]  # thin bins are noise
    rated = yaml.safe_load((ROOT / "configs" / "backtest.yaml").read_text())["rated_speed_ms"]
    fig, ax = plt.subplots(figsize=(8, 4.4))
    ax.plot(
        pc["ws100_bin_ms"], 100 * pc["mean_cf"], color=BLUE, linewidth=2, marker="o", markersize=6
    )
    ax.axvline(rated, color=MUTED, linewidth=1, linestyle="--")
    ax.annotate(
        f"About {rated} m/s: most turbines\nare at full power, so more\nwind adds little.\n\n"
        "It never reaches 100%: the\nwind is never strong everywhere\nat once, and some "
        "output is\nturned down (curtailment).",
        (rated, 52),  # empty area under the flat part of the curve
        xytext=(8, 0),
        textcoords="offset points",
        color=TEXT,
        fontsize=9,
        va="top",
    )
    ax.set_xlabel("Forecast wind speed at 100 m, average of 8 locations (m/s)")
    ax.set_ylabel("GB wind output (% of capacity)")
    ax.set_ylim(0, 100)
    ax.set_title(
        "More wind means more power, but only up to a point\n"
        "Hourly data 2024-03 to 2026-11, bins with at least 100 hours",
        loc="left",
    )
    ax.grid(axis="x", visible=False)
    fig.tight_layout()
    fig.savefig(FIGURES / "power_curve.png", dpi=150)
    plt.close(fig)


def mae_by_forecast() -> None:
    m = pd.read_csv(RESULTS / "metrics_by_month.csv", index_col="month").loc["ALL"]
    obs = pd.read_csv(RESULTS / "weather_mode_comparison.csv")
    obs_mae = float(obs.loc[obs["weather_mode"].str.contains("upper bound"), "mae_lgbm_mw"].iloc[0])
    bars = [
        ("Persistence (copy the value from 2 days before)", m["mae_persistence_mw"], LIGHT_GREY),
        ("Seasonal (average for that month and hour)", m["mae_seasonal_mw"], LIGHT_GREY),
        ("NESO's forecast, as published", m["mae_neso_mw"], LIGHT_GREY),
        ("NESO's forecast, bias removed", m["mae_neso_adj_mw"], LIGHT_GREY),
        ("Our forecast (LightGBM)", m["mae_lgbm_mw"], BLUE),
        ("Ours with perfect weather knowledge (not possible in real life)", obs_mae, "white"),
    ]
    fig, ax = plt.subplots(figsize=(9, 4.2))
    y = list(range(len(bars)))[::-1]
    for yi, (_label, value, color) in zip(y, bars, strict=True):
        hatch = "///" if color == "white" else None
        ax.barh(
            yi,
            value,
            height=0.6,
            color=color,
            edgecolor=BLUE if hatch else color,
            hatch=hatch,
            linewidth=1,
        )
        ax.annotate(
            f"{value:,.0f} MW",
            (value, yi),
            xytext=(5, 0),
            textcoords="offset points",
            va="center",
            color=TEXT,
            fontsize=9,
        )
    ax.set_yticks(y, [b[0] for b in bars])
    ax.set_xlabel("Average size of the miss per hour (MAE, MW). Shorter is better.")
    ax.set_xlim(0, max(b[1] for b in bars) * 1.15)
    ax.grid(axis="y", visible=False)
    ax.set_title(f"How far off is each forecast, on average?\n{_period()}, every hour", loc="left")
    fig.tight_layout()
    fig.savefig(FIGURES / "mae_by_forecast.png", dpi=150)
    plt.close(fig)


def agent_faults() -> None:
    det = pd.read_csv(ROOT / "results" / "agent" / "fault_detection.csv")
    cols = [c for c in det.columns if c.startswith("run")] + [
        next(c for c in det.columns if c.startswith("rules"))
    ]
    names = ["Agent\nrun 1", "Agent\nrun 2", "Agent\nrun 3", "Rule\nchecker*"]
    fig, ax = plt.subplots(figsize=(8.5, 6.2))
    n = len(det)
    for i, row in det.iterrows():
        yy = n - 1 - i
        for j, c in enumerate(cols):
            found = row[c] == "found"
            ax.scatter(
                j,
                yy,
                s=150,
                facecolor=BLUE if found else "white",
                edgecolor=BLUE if found else MUTED,
                linewidth=1.5,
                zorder=3,
            )
            if not found:
                ax.annotate("×", (j, yy), ha="center", va="center", color=MUTED, fontsize=10)
    held = det["set"].eq("held_out")
    boundary = n - 1 - held.idxmax() + 0.5
    ax.axhline(boundary, color=MUTED, linewidth=1, linestyle="--")
    labels = [
        f"{f}{' (held-out)' if st == 'held_out' else ''}: {nm}"
        for f, st, nm in zip(det["fault"], det["set"], det["name"], strict=True)
    ]
    ax.set_yticks(range(n)[::-1], labels)
    ax.set_xticks(range(len(cols)), names)
    ax.xaxis.tick_top()
    ax.set_xlim(-0.6, len(cols) - 0.4)
    ax.set_ylim(-0.7, n - 0.3)
    ax.grid(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_visible(False)
    ax.tick_params(length=0)
    ax.scatter([], [], s=100, facecolor=BLUE, edgecolor=BLUE, label="caught")
    ax.scatter([], [], s=100, facecolor="white", edgecolor=MUTED, label="missed (×)")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.1), ncol=2, fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.text(
        0.01,
        0.98,
        "Which planted mistakes were caught? (January 2026 data)",
        color=TEXT,
        fontsize=12,
        va="top",
    )
    fig.text(
        0.01,
        0.945,
        "Below the dashed line: held-out mistakes, written after the rule checker was frozen, "
        "so no rule targets them.\n*The rule checker was written by someone who knew the "
        "planted mistakes.",
        color=MUTED,
        fontsize=8.5,
        va="top",
    )
    fig.savefig(FIGURES / "agent_faults.png", dpi=150)
    plt.close(fig)


def timeline() -> None:
    """A diagram, not data: when each input is known, relative to the forecast."""
    fig, ax = plt.subplots(figsize=(9, 2.9))
    ax.axvspan(48, 72, color=BLUE, alpha=0.12, linewidth=0)
    ax.annotate("Day D: the 24 hours we forecast", (60, 0.82), ha="center", color=TEXT, fontsize=10)
    line_y = 0.5
    ax.axhline(line_y, color=MUTED, linewidth=1)
    events = [  # (hour, text, label above the line?, label to the right of the point?)
        (24, "00:00 on D−1:\nweather model run starts", True, False),
        (32, "about 08:00 on D−1:\nweather forecast published", False, False),
        (36, "12:00 on D−1:\nOUR FORECAST IS MADE", True, True),
    ]
    for x, text, above, right in events:
        star = "OUR" in text
        ax.scatter(
            x,
            line_y,
            s=180 if star else 60,
            marker="*" if star else "o",
            color=ORANGE if star else MUTED,
            zorder=3,
        )
        ax.annotate(
            text,
            (x, line_y),
            xytext=(8 if right else -8, 10 if above else -10),
            textcoords="offset points",
            ha="left" if right else "right",
            va="bottom" if above else "top",
            color=TEXT,
            fontsize=8.5,
            fontweight="bold" if star else None,
        )
    ax.annotate(
        "", xy=(0, 0.02), xytext=(48, 0.02), arrowprops={"arrowstyle": "<-", "color": MUTED}
    )
    ax.annotate(
        "newest generation data we may use: 48 h before each hour we forecast",
        (24, 0.02),
        xytext=(0, -4),
        textcoords="offset points",
        ha="center",
        va="top",
        color=MUTED,
        fontsize=8,
    )
    ax.set_xticks([0, 24, 48, 72], ["start of D−2", "start of D−1", "start of D", "end of D"])
    ax.set_xlim(-2, 74)
    ax.set_ylim(-0.3, 1)
    ax.set_yticks([])
    ax.grid(False)
    ax.spines["left"].set_visible(False)
    ax.set_title(
        "No peeking: everything the forecast uses was known by 12:00 the day before", loc="left"
    )
    fig.tight_layout()
    fig.savefig(FIGURES / "timeline.png", dpi=150)
    plt.close(fig)


def main() -> None:
    FIGURES.mkdir(exist_ok=True)
    monthly_skill()
    error_by_wind_bucket()
    error_by_hour()
    example_week()
    power_curve()
    mae_by_forecast()
    agent_faults()
    timeline()
    print(f"wrote figures to {FIGURES}")


if __name__ == "__main__":
    main()
