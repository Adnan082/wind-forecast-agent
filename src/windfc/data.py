"""Download, cache and align every input to one hourly UTC table (CLAUDE.md §4, §8).

No cleaning happens here. Missing hours stay missing and the half-hour count per hour is kept,
so the agent and the fault benchmark see the data as published (§8 pipeline order).

Run with `make data` (or `python -m windfc.data`). Cached files are never downloaded again.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pandas as pd
import requests
import yaml

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
INTERIM = ROOT / "data" / "interim"
ALIGNED_PATH = INTERIM / "aligned.parquet"

NESO_API = "https://api.neso.energy/api/3/action/resource_show"
NESO_GEN_RESOURCE = "f93d1835-75bc-43e5-84ad-12472b180a98"  # historic generation mix
NESO_FC_RESOURCE = "7524ec65-f782-4258-aaf8-5b926c17b966"  # day-ahead wind forecast archive
ELEXON_WINDFOR = "https://data.elexon.co.uk/bmrs/api/v1/datasets/WINDFOR/stream"
OM_SINGLE_RUNS = "https://single-runs-api.open-meteo.com/v1/forecast"
OM_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
OM_MODEL = "ecmwf_ifs"  # IFS HRES 9 km, for both forecast runs and observed (§12)
OM_HOURLY = ["wind_speed_100m", "wind_speed_10m", "wind_direction_100m"]
OM_SHORT = {"wind_speed_100m": "ws100", "wind_speed_10m": "ws10", "wind_direction_100m": "wd100"}

DECISION_HOUR_UTC = 12  # forecast for day D is made at 12:00 UTC on D-1 (§3.1)

# --------------------------------------------------------------------------------------------
# Downloads (network). Each writes one file under data/raw and skips it if it already exists.
# --------------------------------------------------------------------------------------------


# Open-Meteo's free tier allows 5,000 calls per hour and counts each location in a request as a
# call, so 8 points per request means at most ~600 requests per hour: one every 6.5 s is safe.
OM_MIN_INTERVAL_S = 6.5
RATE_LIMIT_WAIT_S = 600  # on HTTP 429, wait 10 min before retrying (hourly window)
_last_om_call = 0.0


def _throttle_open_meteo() -> None:
    global _last_om_call
    wait = OM_MIN_INTERVAL_S - (time.monotonic() - _last_om_call)
    if wait > 0:
        time.sleep(wait)
    _last_om_call = time.monotonic()


def _get(url: str, params: dict[str, Any] | None = None, tries: int = 8) -> requests.Response:
    for attempt in range(tries):
        try:
            r = requests.get(url, params=params, timeout=60)
            if r.status_code == 429:
                print(f"  rate limited ({r.text[:80]}); waiting {RATE_LIMIT_WAIT_S} s", flush=True)
                time.sleep(RATE_LIMIT_WAIT_S)
                continue
            if r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            return r
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError):
            if attempt == tries - 1:
                raise
            time.sleep(2 ** (attempt + 1))  # back off on server hiccups
    raise RuntimeError(f"gave up on {url} after {tries} tries")


def download_neso_csv(resource_id: str, path: Path) -> Path:
    if path.exists():
        return path
    # The CSV URL contains a timestamp that changes on every NESO update, so look it up.
    url = _get(NESO_API, {"id": resource_id}).json()["result"]["url"]
    r = _get(url)
    r.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(r.content)
    return path


def download_windfor(day: pd.Timestamp) -> Path:
    """All WINDFOR versions published between 00:00 and 12:00 UTC on D-1 (covering day D)."""
    path = RAW / "elexon" / "windfor" / f"{day:%Y-%m-%d}.json"
    if path.exists():
        return path
    issue_day = day - pd.Timedelta(days=1)
    params = {
        "publishDateTimeFrom": f"{issue_day:%Y-%m-%d}T00:00:00Z",
        "publishDateTimeTo": f"{issue_day:%Y-%m-%d}T{DECISION_HOUR_UTC:02d}:00:00Z",
    }
    r = _get(ELEXON_WINDFOR, params)
    r.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(r.text)
    return path


def download_single_run(run_day: pd.Timestamp, points: list[dict]) -> Path:
    """The 00z ECMWF run on run_day, first 48 h, for all points in one request."""
    path = RAW / "openmeteo" / "single_runs" / f"{run_day:%Y-%m-%d}.json"
    if path.exists():
        return path
    params = {
        "latitude": ",".join(str(p["lat"]) for p in points),
        "longitude": ",".join(str(p["lon"]) for p in points),
        "models": OM_MODEL,
        "run": f"{run_day:%Y-%m-%d}T00:00",
        "hourly": ",".join(OM_HOURLY),
        "wind_speed_unit": "ms",
        "forecast_hours": 48,
    }
    _throttle_open_meteo()
    r = _get(OM_SINGLE_RUNS, params)
    # A 400 "run not available" is a permanent answer, so cache it rather than asking again.
    if r.status_code not in (200, 400):
        r.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(r.text)
    return path


def download_observed(start: pd.Timestamp, end: pd.Timestamp, points: list[dict]) -> Path:
    path = RAW / "openmeteo" / "archive" / f"{start:%Y-%m-%d}_{end:%Y-%m-%d}.json"
    if path.exists():
        return path
    params = {
        "latitude": ",".join(str(p["lat"]) for p in points),
        "longitude": ",".join(str(p["lon"]) for p in points),
        "models": OM_MODEL,
        "start_date": f"{start:%Y-%m-%d}",
        "end_date": f"{end:%Y-%m-%d}",
        "hourly": ",".join(OM_HOURLY),
        "wind_speed_unit": "ms",
    }
    _throttle_open_meteo()
    r = _get(OM_ARCHIVE, params)
    r.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(r.text)
    return path


# --------------------------------------------------------------------------------------------
# Alignment (pure functions, tested in tests/test_alignment.py)
# --------------------------------------------------------------------------------------------


def generation_hourly(gen: pd.DataFrame) -> pd.DataFrame:
    """Half-hourly NESO mix -> hourly mean, keeping how many half-hours fed each hour.

    `DATETIME` is already UTC (§12: clock-change days have 48 rows), so no time-zone conversion.
    Duplicate half-hours are not removed: they show up as gen_n_halfhours > 2.
    """
    hour = pd.to_datetime(gen["DATETIME"], utc=True).dt.floor("h")
    g = gen.assign(hour=hour).groupby("hour")
    out = pd.DataFrame(
        {
            "gen_wind_mw": g["WIND"].mean(),
            "gen_wind_emb_mw": g["WIND_EMB"].mean(),
            "gen_n_halfhours": g.size(),
        }
    )
    out.index.name = "time_utc"
    return out


def capacity_by_target_day(archive: pd.DataFrame, lag_days: int) -> pd.Series:
    """Capacity used for target day D = median NESO `Capacity` on UTC day D - lag_days (ADR-015)."""
    day = pd.to_datetime(archive["Datetime_GMT"], utc=True).dt.normalize()
    daily = archive.groupby(day)["Capacity"].median()
    daily.index = daily.index + pd.Timedelta(days=lag_days)
    daily.index.name = "day_utc"
    return daily.rename("capacity_mw")


def windfor_for_day(records: list[dict], day: pd.Timestamp) -> pd.DataFrame:
    """Hours of day D from the latest WINDFOR version published at or before 12:00 UTC on D-1."""
    cols = ["neso_fc_mw", "neso_publish_time"]
    if not records:
        return pd.DataFrame(columns=cols, index=pd.DatetimeIndex([], tz="UTC", name="time_utc"))
    df = pd.DataFrame(records)
    df["publishTime"] = pd.to_datetime(df["publishTime"], utc=True)
    df["startTime"] = pd.to_datetime(df["startTime"], utc=True)
    cutoff = day - pd.Timedelta(days=1) + pd.Timedelta(hours=DECISION_HOUR_UTC)
    legal = df[df["publishTime"] <= cutoff]
    latest = legal[legal["publishTime"] == legal["publishTime"].max()]
    next_day = day + pd.Timedelta(days=1)
    in_day = latest[(latest["startTime"] >= day) & (latest["startTime"] < next_day)]
    out = pd.DataFrame(
        {
            "neso_fc_mw": in_day["generation"].to_numpy(dtype=float),
            "neso_publish_time": in_day["publishTime"].to_numpy(),
        },
        index=pd.DatetimeIndex(in_day["startTime"], name="time_utc"),
    )
    return out.sort_index()


def _locations(payload: dict | list) -> list[dict]:
    # Open-Meteo returns a dict for one location and a list (in request order) for several.
    return payload if isinstance(payload, list) else [payload]


def _weather_columns(payload: dict | list, points: list[dict], prefix: str) -> pd.DataFrame:
    frames = []
    for loc, point in zip(_locations(payload), points, strict=True):
        h = loc["hourly"]
        idx = pd.DatetimeIndex(pd.to_datetime(h["time"]).tz_localize("UTC"), name="time_utc")
        frames.append(
            pd.DataFrame(
                {f"{prefix}_{OM_SHORT[v]}_{point['name']}": h[v] for v in OM_HOURLY},
                index=idx,
                dtype=float,
            )
        )
    return pd.concat(frames, axis=1)


def weather_for_day(
    payload: dict | list, run_day: pd.Timestamp, points: list[dict]
) -> pd.DataFrame:
    """Forecast weather for day D = run_day + 1 from the 00z run on run_day (leads 24-47 h)."""
    if isinstance(payload, dict) and payload.get("error"):
        return pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC", name="time_utc"))
    wx = _weather_columns(payload, points, "wx")
    day = run_day + pd.Timedelta(days=1)
    wx = wx[(wx.index >= day) & (wx.index < day + pd.Timedelta(days=1))].copy()
    wx["wx_run_time"] = run_day
    wx["wx_lead_h"] = ((wx.index - run_day) / pd.Timedelta(hours=1)).astype(int)
    return wx


def observed_weather(payload: dict | list, points: list[dict]) -> pd.DataFrame:
    """Observed/reanalysis weather. Prefixed `obs_`, never `wx_`, so it can't pass as a forecast."""
    return _weather_columns(payload, points, "obs")


def assemble(
    gen_hourly: pd.DataFrame,
    capacity: pd.Series,
    neso_fc: pd.DataFrame,
    wx: pd.DataFrame,
    obs: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp,
) -> pd.DataFrame:
    """Join everything onto a complete hourly UTC index from start 00:00 to end 23:00."""
    index = pd.date_range(start, end + pd.Timedelta(hours=23), freq="h", tz="UTC", name="time_utc")
    out = gen_hourly.reindex(index)
    out["gen_n_halfhours"] = out["gen_n_halfhours"].fillna(0).astype(int)
    out["capacity_mw"] = capacity.reindex(index.normalize()).to_numpy()
    out = out.join(neso_fc).join(wx).join(obs)
    if not out.index.is_unique:
        raise ValueError("aligned table has duplicate hours")
    return out


# --------------------------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------------------------


def load_config() -> tuple[list[dict], dict]:
    points = yaml.safe_load((ROOT / "configs" / "points.yaml").read_text())["points"]
    backtest = yaml.safe_load((ROOT / "configs" / "backtest.yaml").read_text())
    return points, backtest


def build(points: list[dict], cfg: dict) -> pd.DataFrame:
    start = pd.Timestamp(cfg["data_period"]["start"], tz="UTC")
    end = pd.Timestamp(cfg["data_period"]["end"], tz="UTC")
    days = pd.date_range(start, end, freq="D")

    neso = RAW / "neso"
    gen_path = download_neso_csv(NESO_GEN_RESOURCE, neso / "neso_generation_mix.csv")
    fc_path = download_neso_csv(NESO_FC_RESOURCE, neso / "neso_da_wind_forecast_historic.csv")
    gen = pd.read_csv(gen_path, usecols=["DATETIME", "WIND", "WIND_EMB"])
    archive = pd.read_csv(fc_path, usecols=["Datetime_GMT", "Capacity"])

    neso_parts, wx_parts = [], []
    for i, day in enumerate(days):
        neso_parts.append(windfor_for_day(json.loads(download_windfor(day).read_text()), day))
        run_day = day - pd.Timedelta(days=1)
        payload = json.loads(download_single_run(run_day, points).read_text())
        wx_parts.append(weather_for_day(payload, run_day, points))
        if i % 50 == 0:
            print(f"  {day:%Y-%m-%d} ({i + 1}/{len(days)})", flush=True)

    obs_parts = []
    for year in sorted(set(days.year)):
        y0 = max(start, pd.Timestamp(f"{year}-01-01", tz="UTC"))
        y1 = min(end, pd.Timestamp(f"{year}-12-31", tz="UTC"))
        payload = json.loads(download_observed(y0, y1, points).read_text())
        obs_parts.append(observed_weather(payload, points))

    return assemble(
        generation_hourly(gen),
        capacity_by_target_day(archive, cfg["capacity_lag_days"]),
        pd.concat(neso_parts),
        pd.concat(wx_parts),
        pd.concat(obs_parts),
        start,
        end,
    )


def main() -> None:
    points, cfg = load_config()
    aligned = build(points, cfg)
    INTERIM.mkdir(parents=True, exist_ok=True)
    aligned.to_parquet(ALIGNED_PATH)
    print(f"wrote {ALIGNED_PATH} with {len(aligned)} hours and {aligned.shape[1]} columns")
    missing = aligned.isna().sum()
    print("missing values per column (non-zero only):")
    print(missing[missing > 0].to_string() if missing.any() else "  none")


if __name__ == "__main__":
    main()
