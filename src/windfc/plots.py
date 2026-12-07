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


def main() -> None:
    FIGURES.mkdir(exist_ok=True)
    monthly_skill()
    error_by_wind_bucket()
    error_by_hour()
    print(f"wrote figures to {FIGURES}")


if __name__ == "__main__":
    main()
