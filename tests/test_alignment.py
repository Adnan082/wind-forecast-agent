"""Alignment tests on hand-made data (CLAUDE.md §9): UTC handling on clock-change days,
no duplicate hours, and the correct version of each input for day D."""

import pandas as pd
import pytest

from windfc.data import (
    assemble,
    capacity_by_target_day,
    generation_hourly,
    weather_for_day,
    windfor_for_day,
)

UTC = "UTC"


def _halfhourly_day(day: str) -> pd.DataFrame:
    ts = pd.date_range(day, periods=48, freq="30min", tz=UTC)
    return pd.DataFrame(
        {
            "DATETIME": ts.strftime("%Y-%m-%dT%H:%M:%S"),
            "WIND": range(48),
            "WIND_EMB": 1.0,
        }
    )


@pytest.mark.parametrize("day", ["2025-03-30", "2025-10-26"])  # spring and autumn clock changes
def test_clock_change_day_has_24_utc_hours(day: str) -> None:
    out = generation_hourly(_halfhourly_day(day))
    assert len(out) == 24
    assert out.index.is_unique
    assert str(out.index.tz) == UTC
    assert out.index[0] == pd.Timestamp(day, tz=UTC)
    assert (out["gen_n_halfhours"] == 2).all()
    # hour 0 = mean of half-hours 0 and 1
    assert out["gen_wind_mw"].iloc[0] == 0.5


def test_duplicate_halfhour_is_kept_visible_not_cleaned() -> None:
    gen = _halfhourly_day("2025-01-15")
    gen = pd.concat([gen, gen.iloc[[0]]])
    out = generation_hourly(gen)
    assert out["gen_n_halfhours"].iloc[0] == 3


def test_windfor_uses_latest_version_at_or_before_noon_on_d_minus_1() -> None:
    day = pd.Timestamp("2025-11-10", tz=UTC)
    hours = pd.date_range(day, periods=24, freq="h", tz=UTC)

    def version(publish: str, value: float) -> list[dict]:
        return [
            {"publishTime": publish, "startTime": h.isoformat(), "generation": value} for h in hours
        ]

    records = (
        version("2025-11-09T09:30:00Z", 1.0)
        + version("2025-11-09T11:30:00Z", 2.0)  # latest legal version
        + version("2025-11-09T12:30:00Z", 3.0)  # too late
    )
    out = windfor_for_day(records, day)
    assert len(out) == 24
    assert (out["neso_fc_mw"] == 2.0).all()
    assert (out["neso_publish_time"] == pd.Timestamp("2025-11-09T11:30", tz=UTC)).all()


def test_weather_comes_from_00z_run_on_d_minus_1_with_leads_24_to_47() -> None:
    run_day = pd.Timestamp("2025-11-09", tz=UTC)
    times = pd.date_range(run_day, periods=48, freq="h").strftime("%Y-%m-%dT%H:%M").tolist()
    payload = [
        {
            "hourly": {
                "time": times,
                "wind_speed_100m": list(range(48)),
                "wind_speed_10m": [0.0] * 48,
                "wind_direction_100m": [180.0] * 48,
            }
        }
    ]
    out = weather_for_day(payload, run_day, [{"name": "p1"}])
    assert len(out) == 24
    assert out.index[0] == pd.Timestamp("2025-11-10", tz=UTC)
    assert out["wx_lead_h"].tolist() == list(range(24, 48))
    assert (out["wx_run_time"] == run_day).all()
    assert out["wx_ws100_p1"].iloc[0] == 24


def test_capacity_for_day_d_comes_from_d_minus_lag() -> None:
    archive = pd.DataFrame(
        {
            "Datetime_GMT": ["2025-01-01T00:00:00", "2025-01-01T12:00:00", "2025-01-02T00:00:00"],
            "Capacity": [100, 100, 200],
        }
    )
    cap = capacity_by_target_day(archive, lag_days=7)
    assert cap[pd.Timestamp("2025-01-08", tz=UTC)] == 100
    assert cap[pd.Timestamp("2025-01-09", tz=UTC)] == 200


def test_assemble_gives_complete_unique_hourly_index_with_gaps_left_as_nan() -> None:
    start = pd.Timestamp("2025-03-29", tz=UTC)
    end = pd.Timestamp("2025-03-31", tz=UTC)
    gen = generation_hourly(_halfhourly_day("2025-03-30"))  # only the middle day has data
    empty = pd.DataFrame(index=pd.DatetimeIndex([], tz=UTC, name="time_utc"))
    out = assemble(gen, pd.Series(dtype=float), empty, empty, empty, start, end)
    assert len(out) == 72
    assert out.index.is_unique
    assert out["gen_wind_mw"].isna().sum() == 48
    assert (out["gen_n_halfhours"] == 0).sum() == 48
