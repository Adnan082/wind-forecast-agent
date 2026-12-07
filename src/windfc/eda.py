"""Quick EDA before PREDICTIONS.md (CLAUDE.md §10, gate 3).

Benchmarks only: persistence and NESO as published. No model is trained and nothing is fitted,
so these numbers can be seen before predictions are written down.
Writes CSVs to results/eda/.
"""

from __future__ import annotations

import pandas as pd

from windfc.data import ALIGNED_PATH, ROOT

OUT = ROOT / "results" / "eda"


def benchmark_errors(a: pd.DataFrame) -> pd.DataFrame:
    """Per-hour actual, persistence (same hour 48 h earlier) and NESO forecast, in MW."""
    return pd.DataFrame(
        {
            "actual": a["gen_wind_mw"],
            # The index is a complete hourly range, so shifting 48 rows is exactly 48 hours.
            "persistence": a["gen_wind_mw"].shift(48),
            "neso": a["neso_fc_mw"],
            "mean_ws100": a.filter(like="wx_ws100_").mean(axis=1),
            "cf": a["gen_wind_mw"] / a["capacity_mw"],
        }
    ).dropna(subset=["persistence"])


def by_month(e: pd.DataFrame) -> pd.DataFrame:
    g = e.groupby(e.index.strftime("%Y-%m"))
    out = pd.DataFrame(
        {
            "mean_actual_mw": g["actual"].mean(),
            "mae_persistence_mw": g.apply(lambda d: (d.persistence - d.actual).abs().mean()),
            "mae_neso_mw": g.apply(lambda d: (d.neso - d.actual).abs().mean()),
            "bias_neso_mw": g.apply(lambda d: (d.neso - d.actual).mean()),
        }
    )
    out["neso_skill_vs_persistence"] = 1 - out.mae_neso_mw / out.mae_persistence_mw
    out.index.name = "month"
    return out.round(3)


def overall(e: pd.DataFrame) -> pd.DataFrame:
    mae_p = (e.persistence - e.actual).abs().mean()
    err = e.neso - e.actual
    mae_n = err.abs().mean()
    return pd.DataFrame(
        {
            "hours": [len(e)],
            "mean_actual_mw": [e.actual.mean()],
            "mae_persistence_mw": [mae_p],
            "mae_neso_mw": [mae_n],
            "bias_neso_mw": [err.mean()],
            # Error split: RMSE^2 = bias^2 + std^2. Removing the whole-period mean offset is
            # in-sample, so this is only a rough target for PREDICTIONS.md, not the ADR-016 line.
            "std_neso_error_mw": [err.std()],
            "mae_neso_offset_removed_insample_mw": [(err - err.mean()).abs().mean()],
            "neso_skill_vs_persistence": [1 - mae_n / mae_p],
        }
    ).round(3)


def power_curve(e: pd.DataFrame) -> pd.DataFrame:
    """Capacity factor by mean forecast 100 m wind speed (1 m/s bins): where output levels off."""
    bins = e["mean_ws100"].clip(upper=20) // 1
    g = e.groupby(bins)
    out = pd.DataFrame(
        {"hours": g.size(), "mean_cf": g["cf"].mean(), "p90_cf": g["cf"].quantile(0.9)}
    )
    out.index.name = "ws100_bin_ms"
    return out.round(3)


def by_hour(e: pd.DataFrame) -> pd.DataFrame:
    g = e.groupby(e.index.hour)
    out = pd.DataFrame(
        {
            "mae_persistence_mw": g.apply(lambda d: (d.persistence - d.actual).abs().mean()),
            "mae_neso_mw": g.apply(lambda d: (d.neso - d.actual).abs().mean()),
        }
    )
    out.index.name = "hour_utc"
    return out.round(1)


def main() -> None:
    e = benchmark_errors(pd.read_parquet(ALIGNED_PATH))
    OUT.mkdir(parents=True, exist_ok=True)
    tables = {
        "benchmarks_overall": overall(e),
        "benchmarks_by_month": by_month(e),
        "benchmarks_by_hour": by_hour(e),
        "power_curve": power_curve(e),
    }
    for name, table in tables.items():
        table.to_csv(OUT / f"{name}.csv")
        print(f"\n== {name} ==\n{table.to_string()}")


if __name__ == "__main__":
    main()
