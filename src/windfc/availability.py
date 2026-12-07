"""When each input becomes available, so leakage can be tested rather than assumed (CLAUDE.md §3.1).

Every feature is declared with a source kind. For each row (target hour) we compute the time its
input could first be known, and compare it with the decision time: 12:00 UTC on D-1.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

DECISION_HOUR_UTC = 12

# Generation is published within about an hour (§12). One hour of slack on top keeps it safe.
GENERATION_PUBLICATION_DELAY = pd.Timedelta(hours=2)
# ECMWF's 00z run is disseminated about 6-8 h after initialisation; 8 h is the conservative end.
WEATHER_RUN_DELAY = pd.Timedelta(hours=8)


@dataclass(frozen=True)
class Source:
    """Where a feature comes from. kind is one of: calendar, generation, weather, neso, capacity."""

    kind: str
    lag_hours: int = 0  # for kind "generation" (hours before the target) and "capacity" (days x 24)


def decision_time(target: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """12:00 UTC on the day before each target hour's day."""
    return target.normalize() - pd.Timedelta(days=1) + pd.Timedelta(hours=DECISION_HOUR_UTC)


def available_at(source: Source, aligned: pd.DataFrame) -> pd.Series:
    """Time each row's input for this source was first available."""
    idx = aligned.index
    if source.kind == "calendar":
        # Hour, weekday and month of the target are known in advance.
        # Any time well before the data works; Timestamp.min would overflow in the margin maths.
        return pd.Series(pd.Timestamp("1970-01-01", tz="UTC"), index=idx)
    if source.kind == "generation":
        # The hour starting at t - lag is complete at t - lag + 1 h, then it must be published.
        lagged_hour_end = idx - pd.Timedelta(hours=source.lag_hours) + pd.Timedelta(hours=1)
        return pd.Series(lagged_hour_end + GENERATION_PUBLICATION_DELAY, index=idx)
    if source.kind == "weather":
        return pd.Series(aligned["wx_run_time"] + WEATHER_RUN_DELAY, index=idx)
    if source.kind == "neso":
        return pd.Series(aligned["neso_publish_time"], index=idx)
    if source.kind == "capacity":
        # Capacity for day D is the value for day D - lag (ADR-015), complete at that day's end.
        source_day = idx.normalize() - pd.Timedelta(hours=source.lag_hours)
        return pd.Series(source_day + pd.Timedelta(days=1), index=idx)
    raise ValueError(f"unknown source kind: {source.kind}")


def leakage_report(spec: dict[str, Source], aligned: pd.DataFrame) -> pd.DataFrame:
    """One row per feature with the number of target hours whose input arrives too late."""
    cutoff = pd.Series(decision_time(aligned.index), index=aligned.index)
    rows = []
    for name, source in spec.items():
        avail = available_at(source, aligned)
        late = avail > cutoff
        rows.append(
            {
                "feature": name,
                "kind": source.kind,
                "late_hours": int(late.sum()),
                "worst_margin": (cutoff - avail).min(),  # negative means too late
            }
        )
    return pd.DataFrame(rows)
