"""Scoring rules on hand-made findings with known answers (CLAUDE.md §8 step 4)."""

import pandas as pd

from test_tools import make_table
from windfc.agent.faults import Fault
from windfc.agent.score import score_source, summarise
from windfc.agent.tools import Toolbox

SPIKE = Fault(
    "F04",
    "core",
    "spike",
    "gen_wind_mw",
    "2025-01-02 05:00",
    "2025-01-02 05:00",
    ["check_range"],
    "",
)
STEP = Fault(
    "F10",
    "core",
    "level",
    "gen_wind_mw",
    "2025-01-04 00:00",
    "2025-01-04 23:00",
    ["check_relationship"],
    "",
)
HELD = Fault(
    "F12",
    "held_out",
    "halved",
    "gen_wind_mw",
    "2025-01-05 10:00",
    "2025-01-05 15:00",
    ["check_relationship"],
    "",
)
NATURAL = Fault(
    "N01",
    "natural",
    "real anomaly",
    "gen_wind_mw",
    "2025-01-03 00:00",
    "2025-01-03 23:00",
    ["check_relationship"],
    "",
)
FAULTS = [SPIKE, STEP, HELD, NATURAL]


def tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    clean = make_table()
    day3 = clean["time_utc"].dt.floor("D") == pd.Timestamp("2025-01-03", tz="UTC")
    # A real anomaly present in BOTH tables: generation shape reversed on 3 Jan.
    clean.loc[day3, "gen_wind_mw"] = clean.loc[day3, "gen_wind_mw"].to_numpy()[::-1]
    bad = clean.copy()
    bad.loc[29, "gen_wind_mw"] = 60000.0  # the spike, 2025-01-02 05:00
    return clean, bad


def test_found_missed_natural_invented_and_wrong_fixes(tmp_path) -> None:
    clean, bad = tables()
    box = Toolbox(bad, tmp_path)
    box.check_range("gen_wind_mw", 0, 20000)
    box.propose_fix("range-1", "drop")  # the spike: found, correct fix
    rel = box.check_relationship("gen_wind_mw", "wx_ws100_a")
    natural_id = next(i["issue_id"] for i in rel["items"] if i["day"] == "2025-01-03")
    box.propose_fix(natural_id, "drop")  # a real anomaly, dropped: natural but a wrong fix
    box.check_range("gen_wind_mw", 0, 3000)  # silly threshold: flags lots of correct data
    silly = next(i.id for i in box.issues.values() if i.start >= "2025-01-05 16:00")
    box.propose_fix(silly, "flag_only")  # invented, but harmless

    df, outcome = score_source(box.findings(), FAULTS, bad, clean)
    assert outcome == {"F04": "found", "F10": "missed", "F12": "missed"}
    labels = dict(zip(df["id"], df["label"], strict=True))
    assert labels["range-1"] == "fault" and labels[natural_id] == "natural"
    assert labels[silly] == "invented"
    wrong = dict(zip(df["id"], df["wrong_fix"], strict=True))
    assert wrong == {"range-1": False, natural_id: True, silly: False}

    row = summarise("x", df, outcome, FAULTS)
    assert (row["core_found"], row["core_missed"], row["held_out_missed"]) == (1, 1, 1)
    assert (row["natural"], row["invented"], row["wrong_fixes"]) == (1, 1, 1)


def test_relationship_flag_already_present_on_clean_data_is_chance(tmp_path) -> None:
    clean, bad = tables()
    chance_fault = Fault(
        "F99",
        "core",
        "x",
        "gen_wind_mw",
        "2025-01-03 06:00",
        "2025-01-03 08:00",
        ["check_relationship"],
        "",
    )
    box = Toolbox(bad, tmp_path)
    rel = box.check_relationship("gen_wind_mw", "wx_ws100_a")
    box.propose_fix(
        next(i["issue_id"] for i in rel["items"] if i["day"] == "2025-01-03"), "flag_only"
    )
    _, outcome = score_source(box.findings(), [chance_fault], bad, clean)
    assert outcome == {"F99": "chance"}


def test_dropping_duplicated_timestamps_is_a_wrong_fix(tmp_path) -> None:
    clean, _ = tables()
    bad = pd.concat([clean, clean.iloc[48:72]]).sort_values("time_utc", kind="mergesort")
    dup = Fault(
        "F02", "core", "dup", None, "2025-01-03 00:00", "2025-01-03 23:00", ["find_gaps"], ""
    )
    box = Toolbox(bad.reset_index(drop=True), tmp_path)
    box.find_gaps()
    box.propose_fix(next(i.id for i in box.issues.values() if "more than once" in i.detail), "drop")
    df, outcome = score_source(box.findings(), [dup], bad, clean)
    assert outcome == {"F02": "found"} and df["wrong_fix"].tolist() == [True]
