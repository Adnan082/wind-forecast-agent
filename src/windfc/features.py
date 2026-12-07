"""Legal-lag features for the day-ahead model (CLAUDE.md §6).

Every feature is declared in feature_spec() with its source, and tests/test_no_leakage.py checks
each one against 12:00 UTC on D-1.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import yaml

from windfc.availability import Source
from windfc.data import ALIGNED_PATH, INTERIM, ROOT

FEATURES_PATH = INTERIM / "features.parquet"
GENERATION_LAGS_H = (48, 168)  # 2 days and 7 days (§3.1: lags >= 36 h)


def point_names(aligned: pd.DataFrame) -> list[str]:
    return [c.removeprefix("wx_ws100_") for c in aligned.columns if c.startswith("wx_ws100_")]


def feature_spec(points: list[str], capacity_lag_days: int) -> dict[str, Source]:
    """Every model input and where it comes from. Add a feature here or it can't be used."""
    spec: dict[str, Source] = {}
    for p in points:
        spec[f"wx_ws100_{p}"] = Source("weather")
        spec[f"wx_ws100cube_{p}"] = Source("weather")
        spec[f"wx_wd100sin_{p}"] = Source("weather")
        spec[f"wx_wd100cos_{p}"] = Source("weather")
    spec["wx_ws100_mean"] = Source("weather")
    spec["wx_lead_h"] = Source("weather")
    for name in ("hour", "dayofweek", "month"):
        spec[name] = Source("calendar")
    for lag in GENERATION_LAGS_H:
        spec[f"cf_lag{lag}h"] = Source("generation", lag)
    spec["capacity_mw"] = Source("capacity", capacity_lag_days * 24)
    return spec


def benchmark_spec() -> dict[str, Source]:
    """Benchmark columns are not features, but must obey the same availability rule (§3.1)."""
    return {"neso_fc_mw": Source("neso")}


def build_features(aligned: pd.DataFrame, rated_speed_ms: float) -> pd.DataFrame:
    """Feature table plus the target (capacity factor) and the MW columns needed for scoring."""
    points = point_names(aligned)
    out = pd.DataFrame(index=aligned.index)
    for p in points:
        ws = aligned[f"wx_ws100_{p}"]
        wd = np.deg2rad(aligned[f"wx_wd100_{p}"])
        out[f"wx_ws100_{p}"] = ws
        # Power rises with the cube of wind speed until the rated speed, then levels off.
        out[f"wx_ws100cube_{p}"] = ws.clip(upper=rated_speed_ms) ** 3
        out[f"wx_wd100sin_{p}"] = np.sin(wd)
        out[f"wx_wd100cos_{p}"] = np.cos(wd)
    out["wx_ws100_mean"] = aligned[[f"wx_ws100_{p}" for p in points]].mean(axis=1)
    out["wx_lead_h"] = aligned["wx_lead_h"]
    out["hour"] = aligned.index.hour
    out["dayofweek"] = aligned.index.day_of_week
    out["month"] = aligned.index.month

    cf = aligned["gen_wind_mw"] / aligned["capacity_mw"]
    for lag in GENERATION_LAGS_H:
        # The aligned index is a complete hourly range, so shifting rows by `lag` is `lag` hours.
        out[f"cf_lag{lag}h"] = cf.shift(lag)
    out["capacity_mw"] = aligned["capacity_mw"]

    # Not features: the target and what scoring needs.
    out["target_cf"] = cf
    out["actual_mw"] = aligned["gen_wind_mw"]
    out["neso_fc_mw"] = aligned["neso_fc_mw"]
    return out


def main() -> None:
    cfg = yaml.safe_load((ROOT / "configs" / "backtest.yaml").read_text())
    feats = build_features(pd.read_parquet(ALIGNED_PATH), float(cfg["rated_speed_ms"]))
    feats.to_parquet(FEATURES_PATH)
    print(f"wrote {FEATURES_PATH}: {len(feats)} rows, {feats.shape[1]} columns")


if __name__ == "__main__":
    main()
