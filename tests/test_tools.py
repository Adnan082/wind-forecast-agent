"""Each agent tool on hand-made data with a known answer (CLAUDE.md §9)."""

import numpy as np
import pandas as pd
import pytest

from windfc.agent.tools import Toolbox, apply_proposals


def make_table(days: int = 6) -> pd.DataFrame:
    """Clean synthetic data: generation follows a capped cube of a wind speed that varies daily."""
    t = pd.date_range("2025-01-01", periods=24 * days, freq="h", tz="UTC")
    h = np.arange(len(t))
    wind = 9 + 5 * np.sin(2 * np.pi * h / 30)  # varies within every day, 4-14 m/s
    # Kept below capacity on purpose: a plateau at full output would be a genuine flatline.
    gen = 18000 * (wind / 14) ** 3
    return pd.DataFrame(
        {"time_utc": t, "gen_wind_mw": gen, "capacity_mw": 20000.0, "wx_ws100_a": wind}
    )


@pytest.fixture
def tb(tmp_path) -> Toolbox:
    return Toolbox(make_table(), tmp_path, "test")


def kinds(result: dict) -> list[str]:
    return [i["kind"] for i in result["items"]]


# ---- profile ---------------------------------------------------------------------------------


def test_profile_known_answer(tmp_path) -> None:
    t = make_table()
    t.loc[:9, "gen_wind_mw"] = np.nan
    out = Toolbox(t, tmp_path).profile("gen_wind_mw")
    assert out["rows"] == 144 and out["count"] == 134
    assert out["pct_missing"] == pytest.approx(100 * 10 / 144, abs=0.01)
    assert out["max"] == pytest.approx(t["gen_wind_mw"].max(), abs=0.01)
    assert out["mean"] == pytest.approx(t["gen_wind_mw"].mean(), abs=0.01)


def test_profile_unknown_column_returns_error_as_data(tb) -> None:
    out = tb.profile("nope")
    assert "error" in out and "gen_wind_mw" in out["available_columns"]


# ---- find_gaps -------------------------------------------------------------------------------


def test_clean_table_has_no_gaps(tb) -> None:
    assert tb.find_gaps()["found"] == 0


def test_find_gaps_missing_six_hours(tmp_path) -> None:
    t = make_table().drop(index=range(30, 36))
    out = Toolbox(t, tmp_path).find_gaps()
    missing = [i for i in out["items"] if i["kind"] == "missing_timestamps"]
    assert len(missing) == 1 and missing[0]["hours"] == 6
    assert missing[0]["start"] == "2025-01-02 06:00"
    assert "irregular_day" in kinds(out)


def test_find_gaps_duplicated_day(tmp_path) -> None:
    t = make_table()
    t = pd.concat([t, t.iloc[48:72]]).reset_index(drop=True)
    out = Toolbox(t, tmp_path).find_gaps()
    dup = [i for i in out["items"] if i["kind"] == "duplicated_timestamps"]
    assert len(dup) == 1 and dup[0]["hours"] == 24


def test_find_gaps_one_hour_shift_of_a_day(tmp_path) -> None:
    t = make_table()
    day = t["time_utc"].dt.floor("D") == pd.Timestamp("2025-01-03", tz="UTC")
    t.loc[day, "time_utc"] += pd.Timedelta(hours=1)
    out = Toolbox(t, tmp_path).find_gaps()
    assert {"missing_timestamps", "duplicated_timestamps"} <= set(kinds(out))


def test_find_gaps_null_run(tmp_path) -> None:
    t = make_table()
    t.loc[50:55, "wx_ws100_a"] = np.nan
    out = Toolbox(t, tmp_path).find_gaps()
    nulls = [i for i in out["items"] if i["kind"] == "null_values"]
    assert nulls == [nulls[0]] and nulls[0]["column"] == "wx_ws100_a" and nulls[0]["hours"] == 6


# ---- check_range -----------------------------------------------------------------------------


def test_check_range_groups_consecutive_rows(tmp_path) -> None:
    t = make_table()
    t.loc[10:12, "gen_wind_mw"] = -50.0  # 3 negative hours
    t.loc[80, "gen_wind_mw"] = 60000.0  # spike to 3x capacity
    out = Toolbox(t, tmp_path).check_range("gen_wind_mw", 0, 20000)
    assert out["rows_outside"] == 4
    assert [i["hours"] for i in out["items"]] == [3, 1]
    assert out["items"][1]["max"] == 60000.0


def test_check_range_rejects_low_above_high(tb) -> None:
    assert "error" in tb.check_range("gen_wind_mw", 10, 0)


# ---- find_flatlines --------------------------------------------------------------------------


def test_find_flatlines_detects_12_hours_and_respects_min_hours(tmp_path) -> None:
    t = make_table()
    t.loc[20:31, "gen_wind_mw"] = 7777.0
    box = Toolbox(t, tmp_path)
    found = box.find_flatlines("gen_wind_mw", 6)
    assert found["found"] == 1 and found["items"][0]["hours"] == 12
    assert box.find_flatlines("gen_wind_mw", 13)["found"] == 0


def test_find_flatlines_rejects_tiny_min_hours(tb) -> None:
    assert "error" in tb.find_flatlines("gen_wind_mw", 1)


# ---- check_relationship ----------------------------------------------------------------------


def test_relationship_clean_data_not_flagged(tb) -> None:
    assert tb.check_relationship("gen_wind_mw", "wx_ws100_a")["flagged"] == 0


def test_relationship_flags_halved_generation_and_kw_day(tmp_path) -> None:
    t = make_table()
    day2 = t["time_utc"].dt.floor("D") == pd.Timestamp("2025-01-02", tz="UTC")
    day4 = t["time_utc"].dt.floor("D") == pd.Timestamp("2025-01-04", tz="UTC")
    t.loc[day2, "gen_wind_mw"] *= 0.3  # stuck low level
    t.loc[day4, "gen_wind_mw"] *= 1000  # kW instead of MW
    out = Toolbox(t, tmp_path).check_relationship("gen_wind_mw", "wx_ws100_a")
    flagged = {i["day"]: i["reasons"] for i in out["items"]}
    assert "level" in flagged["2025-01-02"]
    assert "level" in flagged["2025-01-04"]


def test_relationship_flags_unexplained_jump_for_6_hours_halved(tmp_path) -> None:
    t = make_table()
    t.loc[56:61, "gen_wind_mw"] *= 0.5  # 6 hours halved inside 2025-01-03
    out = Toolbox(t, tmp_path).check_relationship("gen_wind_mw", "wx_ws100_a")
    flagged = {i["day"]: i["reasons"] for i in out["items"]}
    assert "unexplained_jump" in flagged.get("2025-01-03", [])


def test_relationship_flags_weather_mismatch(tmp_path) -> None:
    t = make_table()
    day = t["time_utc"].dt.floor("D") == pd.Timestamp("2025-01-03", tz="UTC")
    t.loc[day, "gen_wind_mw"] = t.loc[day, "gen_wind_mw"].to_numpy()[::-1]  # wrong shape for wind
    out = Toolbox(t, tmp_path).check_relationship("gen_wind_mw", "wx_ws100_a")
    assert "weak_correlation" in {r for i in out["items"] for r in i["reasons"]}


def test_relationship_computes_mean_wind_when_asked(tb) -> None:
    out = tb.check_relationship("gen_wind_mw", "wx_ws100_mean")
    assert "error" not in out and out["days_checked"] == 6


# ---- propose_fix, apply_proposals, write_report, call ---------------------------------------


def _table_with_gap_and_spike(tmp_path) -> Toolbox:
    t = make_table()
    t.loc[40:41, "gen_wind_mw"] = np.nan  # 2-hour null run
    t.loc[90:95, "gen_wind_mw"] = np.nan  # 6-hour null run
    t.loc[100, "gen_wind_mw"] = 60000.0
    box = Toolbox(t, tmp_path)
    box.find_gaps()
    box.check_range("gen_wind_mw", 0, 20000)
    return box


def _issue_with(box: Toolbox, tool: str, hours: int) -> str:
    return next(i.id for i in box.issues.values() if i.tool == tool and i.hours == hours)


def test_propose_fix_rules(tmp_path) -> None:
    box = _table_with_gap_and_spike(tmp_path)
    short, long = _issue_with(box, "gap", 2), _issue_with(box, "gap", 6)
    assert "proposal_id" in box.propose_fix(short, "interpolate_linear")
    assert "rejected" in box.propose_fix(long, "interpolate_linear")  # longer than 3 h
    assert "rejected" in box.propose_fix(short, "delete_everything")
    assert "rejected" in box.propose_fix("gap-999", "drop")
    assert "proposal_id" in box.propose_fix(long, "flag_only")


def test_apply_proposals_interpolates_and_drops_only_what_was_approved(tmp_path) -> None:
    box = _table_with_gap_and_spike(tmp_path)
    box.propose_fix(_issue_with(box, "gap", 2), "interpolate_linear")
    box.propose_fix(_issue_with(box, "range", 1), "drop")
    fixed = apply_proposals(box.table, box)
    assert len(fixed) == len(box.table) - 1  # only the spike row dropped
    assert fixed.loc[40:41, "gen_wind_mw"].notna().all()  # short gap filled
    assert fixed["gen_wind_mw"].isna().sum() == 6  # long gap untouched
    assert box.table["gen_wind_mw"].isna().sum() == 8  # original table not modified


def test_write_report_saves_file(tb, tmp_path) -> None:
    out = tb.write_report("# Report\nAll good.")
    assert out["done"] and (tmp_path / "report_test.md").read_text().startswith("# Report")
    assert "error" in tb.write_report("   ")


def test_call_returns_errors_as_data(tb) -> None:
    assert "error" in tb.call("rm_rf", {})
    assert "error" in tb.call("profile", {"wrong_arg": 1})
    assert tb.call("profile", {"column": "gen_wind_mw"})["count"] == 144


# ---- rule checker (answer-key-informed baseline) ---------------------------------------------


def test_rules_raise_nothing_on_clean_data(tmp_path) -> None:
    from windfc.agent.rules import run_rules

    box = Toolbox(make_table(), tmp_path)
    run_rules(box)
    assert box.proposals == {}


def test_rules_propose_drop_for_impossible_values_and_flag_flatlines(tmp_path) -> None:
    from windfc.agent.rules import run_rules

    t = make_table()
    t.loc[10:12, "gen_wind_mw"] = -50.0
    t.loc[40:51, "gen_wind_mw"] = 7777.0
    box = Toolbox(t, tmp_path)
    run_rules(box)
    methods = {box.issues[p.issue_id].tool: p.method for p in box.proposals.values()}
    assert methods["range"] == "drop" and methods["flatline"] == "flag_only"
