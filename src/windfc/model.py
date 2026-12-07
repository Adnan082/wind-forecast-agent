"""LightGBM on capacity factor (CLAUDE.md §6, ADR-008). Only features declared in feature_spec()."""

from __future__ import annotations

import lightgbm as lgb
import pandas as pd


def train(train_df: pd.DataFrame, features: list[str], params: dict, seed: int) -> lgb.Booster:
    rows = train_df.dropna(subset=["target_cf"])
    params = dict(params)
    rounds = params.pop("n_estimators")
    params |= {
        "seed": seed,
        "deterministic": True,  # same result on every run (§6 reproducibility)
        "force_row_wise": True,  # needed with deterministic=True for stable results
        "num_threads": 1,
        "verbose": -1,
    }
    data = lgb.Dataset(rows[features], label=rows["target_cf"])
    return lgb.train(params, data, num_boost_round=rounds)


def predict_mw(booster: lgb.Booster, test: pd.DataFrame, features: list[str]) -> pd.Series:
    """Predicted capacity factor, clipped to the physical range [0, 1], converted to MW."""
    cf = pd.Series(booster.predict(test[features]), index=test.index).clip(0, 1)
    return cf * test["capacity_mw"]
