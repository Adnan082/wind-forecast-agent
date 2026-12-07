"""No-leakage tests (CLAUDE.md §3.1, §10 gate 4).

Every feature and benchmark value must be available by 12:00 UTC on D-1. The tests must also FAIL
on a deliberately bad lag, a too-late weather run, a too-late NESO publication and a capacity value
from day D itself.
"""

import numpy as np
import pandas as pd
import pytest

from windfc.availability import Source, leakage_report
from windfc.data import ALIGNED_PATH
from windfc.features import benchmark_spec, build_features, feature_spec, point_names

UTC = "UTC"
CAPACITY_LAG_DAYS = 7
NOT_FEATURES = {"target_cf", "actual_mw", "neso_fc_mw"}


def make_aligned(days: int = 12, run_hour: int = 0, publish: str = "11:30") -> pd.DataFrame:
    idx = pd.date_range("2025-01-01", periods=24 * days, freq="h", tz=UTC, name="time_utc")
    d = idx.normalize()
    rng = np.random.default_rng(0)
    a = pd.DataFrame(index=idx)
    a["gen_wind_mw"] = rng.uniform(1000, 15000, len(idx))
    a["capacity_mw"] = 20000.0
    a["neso_fc_mw"] = 8000.0
    a["neso_publish_time"] = d - pd.Timedelta(days=1) + pd.Timedelta(publish + ":00")
    for p in ("a", "b"):
        a[f"wx_ws100_{p}"] = rng.uniform(0, 20, len(idx))
        a[f"wx_wd100_{p}"] = rng.uniform(0, 360, len(idx))
    a["wx_run_time"] = d - pd.Timedelta(days=1) + pd.Timedelta(hours=run_hour)
    a["wx_lead_h"] = ((idx - a["wx_run_time"]) / pd.Timedelta(hours=1)).astype(int)
    return a


def spec_for(a: pd.DataFrame) -> dict[str, Source]:
    return feature_spec(point_names(a), CAPACITY_LAG_DAYS) | benchmark_spec()


def late(report: pd.DataFrame, feature: str) -> int:
    return int(report.loc[report.feature == feature, "late_hours"].iloc[0])


def test_all_features_and_benchmark_are_available_by_noon_d_minus_1() -> None:
    a = make_aligned()
    report = leakage_report(spec_for(a), a)
    assert report["late_hours"].sum() == 0, report[report.late_hours > 0]


def test_every_feature_column_is_declared_in_the_spec() -> None:
    a = make_aligned()
    built = set(build_features(a, rated_speed_ms=13).columns) - NOT_FEATURES
    assert built == set(feature_spec(point_names(a), CAPACITY_LAG_DAYS))


@pytest.mark.parametrize("lag", [48, 168])
def test_lag_features_really_use_the_declared_lag(lag: int) -> None:
    a = make_aligned()
    f = build_features(a, rated_speed_ms=13)
    cf = a["gen_wind_mw"] / a["capacity_mw"]
    t = a.index[200]
    assert f.loc[t, f"cf_lag{lag}h"] == pytest.approx(cf.loc[t - pd.Timedelta(hours=lag)])


def test_weather_features_come_from_the_recorded_run() -> None:
    a = make_aligned()
    f = build_features(a, rated_speed_ms=13)
    assert (f["wx_ws100_a"] == a["wx_ws100_a"]).all()
    assert (f["wx_ws100cube_a"] == a["wx_ws100_a"].clip(upper=13) ** 3).all()


def test_forecast_weather_is_the_default_and_unknown_modes_are_rejected() -> None:
    a = make_aligned()
    for p in ("a", "b"):
        a[f"obs_ws100_{p}"] = 99.0  # observed weather: must never leak into the default build
        a[f"obs_wd100_{p}"] = 0.0
    assert (build_features(a, rated_speed_ms=13)["wx_ws100_a"] != 99.0).all()
    assert (build_features(a, rated_speed_ms=13, weather="obs")["wx_ws100_a"] == 99.0).all()
    with pytest.raises(ValueError):
        build_features(a, rated_speed_ms=13, weather="observed")


# ---- the test must fail on deliberately bad inputs --------------------------------------------


@pytest.mark.parametrize("bad_lag", [24, 36])
def test_detects_generation_lag_too_short(bad_lag: int) -> None:
    a = make_aligned()
    report = leakage_report({f"cf_lag{bad_lag}h": Source("generation", bad_lag)}, a)
    assert late(report, f"cf_lag{bad_lag}h") > 0


def test_detects_weather_run_too_late() -> None:
    a = make_aligned(run_hour=12)  # 12z run on D-1 is published around 20:00 UTC
    report = leakage_report(spec_for(a), a)
    assert late(report, "wx_ws100_mean") > 0


def test_detects_neso_published_after_noon() -> None:
    a = make_aligned(publish="12:30")
    report = leakage_report(spec_for(a), a)
    assert late(report, "neso_fc_mw") > 0


def test_detects_capacity_from_the_target_day() -> None:
    a = make_aligned()
    report = leakage_report({"capacity_mw": Source("capacity", 0)}, a)
    assert late(report, "capacity_mw") > 0


# ---- the real aligned table (skipped in CI, where data/ is not present) -----------------------


@pytest.mark.skipif(not ALIGNED_PATH.exists(), reason="aligned data not built (run make data)")
def test_real_data_has_no_late_inputs() -> None:
    a = pd.read_parquet(ALIGNED_PATH)
    report = leakage_report(spec_for(a), a)
    assert report["late_hours"].sum() == 0, report[report.late_hours > 0]
