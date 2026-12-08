"""Rolling monthly back-test with an expanding training window (CLAUDE.md §6).

    python -m windfc.backtest tune   # grid search on the validation months only
    python -m windfc.backtest run    # back-test months, with the params frozen in backtest.yaml

For each month M, every forecast is fitted on hours strictly before M and scored on M.
"""

from __future__ import annotations

import itertools
import json
import platform
import sys
from importlib import metadata

import numpy as np
import pandas as pd
import yaml

from windfc import baselines, model
from windfc.data import ROOT
from windfc.features import FEATURES_OBSERVED_PATH, FEATURES_PATH, feature_spec

OUT = ROOT / "results" / "backtest"
CONFIG = ROOT / "configs" / "backtest.yaml"
FORECASTS = ["lgbm", "persistence", "seasonal", "neso", "neso_adj"]


# ---- metrics (tested in tests/test_metrics.py) ------------------------------------------------


def mae(forecast: pd.Series, actual: pd.Series) -> float:
    return float((forecast - actual).abs().mean())


def skill(mae_model: float, mae_reference: float) -> float:
    """1 - MAE_model / MAE_reference: 0 = as good as the reference, negative = worse."""
    return 1.0 - mae_model / mae_reference


def month_metrics(pred: pd.DataFrame) -> dict[str, float]:
    m = {"hours": len(pred), "mean_actual_mw": float(pred["actual"].mean())}
    for f in FORECASTS:
        m[f"mae_{f}_mw"] = mae(pred[f], pred["actual"])
    for ref in ("persistence", "neso", "neso_adj"):
        m[f"skill_lgbm_vs_{ref}"] = skill(m["mae_lgbm_mw"], m[f"mae_{ref}_mw"])
    return m


# ---- back-test loop -------------------------------------------------------------------------


def feature_names(feats: pd.DataFrame, capacity_lag_days: int) -> list[str]:
    points = [c.removeprefix("wx_wd100sin_") for c in feats.columns if c.startswith("wx_wd100sin_")]
    return list(feature_spec(points, capacity_lag_days))


def predict_month(
    feats: pd.DataFrame, month: pd.Period, features: list[str], params: dict, seed: int
) -> pd.DataFrame:
    start = month.start_time.tz_localize("UTC")
    end = (month + 1).start_time.tz_localize("UTC")
    train = feats[feats.index < start]  # strictly before M: no hour of M is ever seen in training
    test = feats[(feats.index >= start) & (feats.index < end)]
    fitted = model.train(train, features, params, seed)
    pred = pd.DataFrame(
        {
            "actual": test["actual_mw"],
            "lgbm": model.predict_mw(fitted, test, features),
            "persistence": baselines.persistence(test),
            "seasonal": baselines.seasonal(train, test),
            "neso": baselines.neso_raw(test),
            "neso_adj": baselines.neso_adjusted(train, test),
        }
    )
    pred["month"] = str(month)
    if pred.isna().any().any():
        raise ValueError(f"missing values in forecasts for {month}:\n{pred.isna().sum()}")
    return pred


def run_months(
    feats: pd.DataFrame, first: str, last: str, features: list[str], params: dict, seed: int
) -> pd.DataFrame:
    months = pd.period_range(first, last, freq="M")
    return pd.concat([predict_month(feats, m, features, params, seed) for m in months])


def metrics_by_month(pred: pd.DataFrame) -> pd.DataFrame:
    rows = {m: month_metrics(g) for m, g in pred.groupby("month")}
    rows["ALL"] = month_metrics(pred)  # pooled over all hours; per-month rows come first (§3.4)
    out = pd.DataFrame.from_dict(rows, orient="index")
    out.index.name = "month"
    return out.round(4)


# ---- uncertainty and breakdowns (gate 6) ------------------------------------------------------


def bootstrap_skill(
    pred: pd.DataFrame, reference: str, resamples: int, seed: int
) -> tuple[float, float, float]:
    """Skill of LightGBM vs a reference with a 95% interval from resampling whole DAYS (ADR-004).

    Hours within a day share weather, so they are not independent; resampling days keeps them
    together. Skill = 1 - sum|err_model| / sum|err_ref| over the drawn days (same hours in both).
    """
    day = pred.index.normalize()
    err = pd.DataFrame(
        {
            "model": (pred["lgbm"] - pred["actual"]).abs(),
            "ref": (pred[reference] - pred["actual"]).abs(),
        }
    )
    daily = err.groupby(day).sum().to_numpy()  # one row per day: [model, reference]
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, len(daily), size=(resamples, len(daily)))
    totals = daily[draws].sum(axis=1)  # resamples x 2
    skills = 1 - totals[:, 0] / totals[:, 1]
    point = 1 - daily[:, 0].sum() / daily[:, 1].sum()
    lo, hi = np.percentile(skills, [2.5, 97.5])
    return float(point), float(lo), float(hi)


def skill_intervals(pred: pd.DataFrame, resamples: int, seed: int) -> pd.DataFrame:
    rows = []
    for ref in ("persistence", "neso", "neso_adj", "seasonal"):
        point, lo, hi = bootstrap_skill(pred, ref, resamples, seed)
        rows.append({"reference": ref, "skill": point, "ci95_low": lo, "ci95_high": hi})
    out = pd.DataFrame(rows)
    out["days"] = pred.index.normalize().nunique()
    out["resamples"] = resamples
    return out.round(4)


def by_wind_bucket(pred: pd.DataFrame, mean_ws100: pd.Series, buckets: int = 5) -> pd.DataFrame:
    """Error by quintile of mean forecast 100 m wind speed. Signed error = forecast - actual,
    so a positive value in the top bucket means over-forecasting (what curtailment would cause)."""
    ws = mean_ws100.reindex(pred.index)
    bucket = pd.qcut(ws, buckets)
    rows = []
    for interval, g in pred.groupby(bucket, observed=True):
        row = {
            "ws100_low_ms": round(interval.left, 2),
            "ws100_high_ms": round(interval.right, 2),
            "hours": len(g),
            "mean_actual_mw": g["actual"].mean(),
        }
        for f in FORECASTS:
            row[f"mae_{f}_mw"] = mae(g[f], g["actual"])
            row[f"signed_{f}_mw"] = (g[f] - g["actual"]).mean()
        rows.append(row)
    return pd.DataFrame(rows).round(1)


def by_hour(pred: pd.DataFrame) -> pd.DataFrame:
    g = pred.groupby(pred.index.hour)
    out = pd.DataFrame(
        {f"mae_{f}_mw": g.apply(lambda d, f=f: mae(d[f], d["actual"])) for f in FORECASTS}
    )
    out.index.name = "hour_utc"
    return out.round(1)


# ---- commands -------------------------------------------------------------------------------


def load() -> tuple[pd.DataFrame, dict, list[str]]:
    cfg = yaml.safe_load(CONFIG.read_text())
    feats = pd.read_parquet(FEATURES_PATH)
    return feats, cfg, feature_names(feats, cfg["capacity_lag_days"])


def tune() -> None:
    feats, cfg, features = load()
    val = cfg["periods"]["validation"]
    grid = cfg["tuning_grid"]
    rows = []
    for values in itertools.product(*grid.values()):
        params = dict(zip(grid.keys(), values, strict=True))
        pred = run_months(feats, val["start"], val["end"], features, params, cfg["seed"])
        rows.append(params | {"val_mae_lgbm_mw": mae(pred["lgbm"], pred["actual"])})
        print(rows[-1], flush=True)
    table = pd.DataFrame(rows).sort_values("val_mae_lgbm_mw")
    OUT.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT / "validation_grid.csv", index=False)
    print("\nbest on validation:\n", table.iloc[0].to_dict())


def write_env(cfg: dict) -> None:
    pkgs = ["numpy", "pandas", "pyarrow", "lightgbm", "PyYAML", "requests", "anthropic"]
    path = ROOT / "results" / "env.json"
    env = json.loads(path.read_text()) if path.exists() else {}  # keep the agent entry
    env |= {
        "python": sys.version.split()[0],
        "os": platform.platform(),
        "date_utc": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
        "packages": {p: metadata.version(p) for p in pkgs},
        "backtest": {"seed": cfg["seed"], "lightgbm": cfg["lightgbm"], "periods": cfg["periods"]},
    }
    path.write_text(json.dumps(env, indent=2))


def run() -> None:
    feats, cfg, features = load()
    if not isinstance(cfg["lightgbm"], dict):
        sys.exit("lightgbm params are not frozen in configs/backtest.yaml; run `tune` first")
    bt = cfg["periods"]["backtest"]
    pred = run_months(feats, bt["start"], bt["end"], features, cfg["lightgbm"], cfg["seed"])
    OUT.mkdir(parents=True, exist_ok=True)
    pred.to_parquet(OUT / "predictions.parquet")
    table = metrics_by_month(pred)
    table.to_csv(OUT / "metrics_by_month.csv")
    write_env(cfg)
    print(table.to_string())
    analyse()


def analyse() -> None:
    """Intervals and breakdowns from the saved back-test predictions (no refitting)."""
    feats, cfg, _ = load()
    pred = pd.read_parquet(OUT / "predictions.parquet")
    tables = {
        "skill_intervals": skill_intervals(pred, cfg["bootstrap"]["resamples"], cfg["seed"]),
        "by_wind_bucket": by_wind_bucket(pred, feats["wx_ws100_mean"]),
        "by_hour": by_hour(pred),
    }
    for name, table in tables.items():
        table.to_csv(OUT / f"{name}.csv", index=name != "skill_intervals")
        print(f"\n== {name} ==\n{table.to_string()}")


UPPER_BOUND_LABEL = "observed weather — upper bound"


def run_observed() -> None:
    """Same months, same frozen params, observed instead of forecast weather (§6 weather-mode
    comparison). The gap to the main run is the cost of weather-forecast error. Not day-ahead."""
    _, cfg, features = load()
    feats = pd.read_parquet(FEATURES_OBSERVED_PATH)
    bt = cfg["periods"]["backtest"]
    pred = run_months(feats, bt["start"], bt["end"], features, cfg["lightgbm"], cfg["seed"])
    forecast = pd.read_parquet(OUT / "predictions.parquet")
    if not pred.index.equals(forecast.index):
        raise ValueError("observed and forecast runs cover different hours")

    mae_fc = mae(forecast["lgbm"], forecast["actual"])
    mae_obs = mae(pred["lgbm"], pred["actual"])
    # Paired day bootstrap of the MAE reduction from perfect weather knowledge.
    both = pd.DataFrame(
        {"actual": forecast["actual"], "lgbm": pred["lgbm"], "fc": forecast["lgbm"]}
    )
    point, lo, hi = bootstrap_skill(both, "fc", cfg["bootstrap"]["resamples"], cfg["seed"])
    table = pd.DataFrame(
        [
            {"weather_mode": "forecast (day-ahead, primary)", "mae_lgbm_mw": mae_fc},
            {"weather_mode": UPPER_BOUND_LABEL, "mae_lgbm_mw": mae_obs},
        ]
    )
    table["mae_reduction_vs_forecast"] = [0.0, point]
    table["ci95_low"] = [None, lo]
    table["ci95_high"] = [None, hi]
    out = OUT / "weather_mode_comparison.csv"
    table.round(4).to_csv(out, index=False)

    month = metrics_by_month(pred)
    month.insert(0, "label", UPPER_BOUND_LABEL)
    month.to_csv(OUT / "metrics_by_month_observed_weather_upper_bound.csv")
    print(table.round(4).to_string(index=False))


if __name__ == "__main__":
    commands = {"tune": tune, "run": run, "analyse": analyse, "run-observed": run_observed}
    commands[sys.argv[1] if len(sys.argv) > 1 else "run"]()
