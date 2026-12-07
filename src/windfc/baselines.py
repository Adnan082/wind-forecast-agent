"""Reference forecasts (CLAUDE.md §4, §6). Each takes the feature table and returns MW for the
rows of the month being tested, fitted only on rows before it."""

from __future__ import annotations

import numpy as np
import pandas as pd


def persistence(test: pd.DataFrame) -> pd.Series:
    """Same hour two days earlier, as a capacity factor, scaled by today's known capacity."""
    return test["cf_lag48h"] * test["capacity_mw"]


def seasonal(train: pd.DataFrame, test: pd.DataFrame) -> pd.Series:
    """Mean capacity factor by (month, hour) in the training window; hour-only if month unseen."""
    by_month_hour = train.groupby(["month", "hour"])["target_cf"].mean()
    by_hour = train.groupby("hour")["target_cf"].mean()
    keys = pd.MultiIndex.from_arrays([test["month"], test["hour"]])
    cf = pd.Series(by_month_hour.reindex(keys).to_numpy(), index=test.index)
    cf = cf.fillna(test["hour"].map(by_hour))
    return cf * test["capacity_mw"]


def neso_raw(test: pd.DataFrame) -> pd.Series:
    return test["neso_fc_mw"]


def neso_adjusted(train: pd.DataFrame, test: pd.DataFrame) -> pd.Series:
    """ADR-016: a + b * NESO, least squares of actual MW on NESO MW over the training window."""
    ok = train[["neso_fc_mw", "actual_mw"]].dropna()
    b, a = np.polyfit(ok["neso_fc_mw"], ok["actual_mw"], deg=1)
    return a + b * test["neso_fc_mw"]
