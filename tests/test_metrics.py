"""Known-answer tests for MAE and skill (CLAUDE.md §9), plus the baselines on hand-made data."""

import pandas as pd
import pytest

from windfc import baselines
from windfc.backtest import bootstrap_skill, mae, month_metrics, skill


def test_mae_known_answer() -> None:
    assert mae(pd.Series([1.0, 2.0, 3.0]), pd.Series([2.0, 2.0, 5.0])) == pytest.approx(1.0)


def test_skill_known_answers() -> None:
    assert skill(50.0, 100.0) == pytest.approx(0.5)  # half the reference's error
    assert skill(100.0, 100.0) == pytest.approx(0.0)
    assert skill(150.0, 100.0) == pytest.approx(-0.5)  # worse than the reference


def test_month_metrics_skill_vs_persistence_and_neso() -> None:
    actual = pd.Series([100.0, 200.0])
    pred = pd.DataFrame(
        {
            "actual": actual,
            "lgbm": actual + 10,  # MAE 10
            "persistence": actual + 40,  # MAE 40
            "seasonal": actual + 50,
            "neso": actual - 20,  # MAE 20
            "neso_adj": actual + 10,  # MAE 10
        }
    )
    m = month_metrics(pred)
    assert m["skill_lgbm_vs_persistence"] == pytest.approx(0.75)
    assert m["skill_lgbm_vs_neso"] == pytest.approx(0.5)
    assert m["skill_lgbm_vs_neso_adj"] == pytest.approx(0.0)


def _pred_days(days: int, model_err: list[float], ref_err: list[float]) -> pd.DataFrame:
    idx = pd.date_range("2025-01-01", periods=24 * days, freq="h", tz="UTC")
    actual = pd.Series(1000.0, index=idx)
    m = pd.Series(model_err, index=pd.unique(idx.normalize())).reindex(idx.normalize()).to_numpy()
    r = pd.Series(ref_err, index=pd.unique(idx.normalize())).reindex(idx.normalize()).to_numpy()
    return pd.DataFrame({"actual": actual, "lgbm": actual + m, "neso": actual + r})


def test_bootstrap_interval_collapses_when_every_day_has_the_same_skill() -> None:
    pred = _pred_days(10, [10.0] * 10, [20.0] * 10)
    point, lo, hi = bootstrap_skill(pred, "neso", resamples=200, seed=0)
    assert point == pytest.approx(0.5) and lo == pytest.approx(0.5) and hi == pytest.approx(0.5)


def test_bootstrap_resamples_days_not_hours() -> None:
    # Half the days the model is perfect, half it is twice as bad as the reference. With 10 days
    # the interval must be wide; resampling 240 independent hours would make it far narrower.
    pred = _pred_days(10, [0.0] * 5 + [40.0] * 5, [20.0] * 10)
    point, lo, hi = bootstrap_skill(pred, "neso", resamples=2000, seed=0)
    assert point == pytest.approx(0.0)
    assert hi - lo > 0.8


def test_neso_adjusted_learns_scale_from_training_window_only() -> None:
    train = pd.DataFrame({"neso_fc_mw": [1000.0, 2000.0, 3000.0], "actual_mw": [900, 1800, 2700]})
    test = pd.DataFrame({"neso_fc_mw": [4000.0]})
    assert baselines.neso_adjusted(train, test).iloc[0] == pytest.approx(3600.0)


def test_seasonal_falls_back_to_hour_mean_for_unseen_month() -> None:
    train = pd.DataFrame({"month": [1, 1], "hour": [0, 0], "target_cf": [0.2, 0.4]})
    test = pd.DataFrame({"month": [1, 2], "hour": [0, 0], "capacity_mw": [100.0, 100.0]})
    assert baselines.seasonal(train, test).tolist() == pytest.approx([30.0, 30.0])
