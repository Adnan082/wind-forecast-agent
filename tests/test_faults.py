"""Fairness of the fault benchmark (CLAUDE.md §8): every fault, core and held-out, is revealed by
at least one tool, and the frozen rule checker finds all 10 core faults."""

import numpy as np
import pandas as pd
import pytest

from test_tools import make_table
from windfc.agent.faults import TOOL_NAME, Fault, inject, overlaps
from windfc.agent.loop import agent_table
from windfc.agent.rules import run_rules
from windfc.agent.tools import Toolbox
from windfc.data import ALIGNED_PATH


def synthetic_month() -> pd.DataFrame:
    t = make_table(days=31)
    t["wx_ws100_b"] = t["wx_ws100_a"] * 0.9 + 0.5
    return t


def sweep(box: Toolbox) -> None:
    """Every tool, with the arguments a careful analyst would use."""
    wind = [c for c in box.table.columns if c.startswith("wx_ws100_")]
    box.find_gaps()
    box.check_range("gen_wind_mw", 0, float(box.table["capacity_mw"].max()))
    for c in ["gen_wind_mw", *wind]:
        box.find_flatlines(c, 6)
    for c in wind:
        box.check_range(c, 0, 60)
    # Mean wind only: single-point relationship checks are noisy, and on the real clean month
    # they already flag several fault days by chance (checked 2026-12-08), so they prove nothing.
    box.check_relationship("gen_wind_mw", "wx_ws100_mean")


def tools_firing(box: Toolbox, fault: Fault, proposals_only: bool = False) -> set[str]:
    """Listed tools whose findings overlap the fault's window."""
    ids = {p.issue_id for p in box.proposals.values()} if proposals_only else set(box.issues)
    return {
        TOOL_NAME[i.tool]
        for i in box.issues.values()
        if i.id in ids
        and TOOL_NAME[i.tool] in fault.detectable_by
        and overlaps(fault, i.start, i.end)
    }


def boxes(table: pd.DataFrame, tmp_path) -> tuple[Toolbox, Toolbox]:
    tools, rules = Toolbox(table, tmp_path), Toolbox(table, tmp_path)
    sweep(tools)
    run_rules(rules)
    return tools, rules


def check_benchmark(table: pd.DataFrame, tmp_path) -> None:
    """A tool only counts if it fires on the fault's window in the faulted table AND does not
    already fire there on the clean table: detection by coincidence is not detection."""
    bad, faults = inject(table)
    assert len(faults) == 12 and sum(f.set == "core" for f in faults) == 10
    tools, rules = boxes(bad, tmp_path)
    tools0, rules0 = boxes(table, tmp_path)
    missed = [f.id for f in faults if not (tools_firing(tools, f) - tools_firing(tools0, f))]
    assert missed == [], f"not revealed by any listed tool: {missed}"
    core_missed = [
        f.id
        for f in faults
        if f.set == "core" and not (tools_firing(rules, f, True) - tools_firing(rules0, f, True))
    ]
    assert core_missed == [], f"rules miss core faults: {core_missed}"


def test_every_fault_is_detectable_and_rules_find_all_core_synthetic(tmp_path) -> None:
    check_benchmark(synthetic_month(), tmp_path)


@pytest.mark.skipif(not ALIGNED_PATH.exists(), reason="aligned data not built (run make data)")
def test_every_fault_is_detectable_and_rules_find_all_core_real_month(tmp_path) -> None:
    check_benchmark(agent_table(pd.read_parquet(ALIGNED_PATH), "2026-01"), tmp_path)


def test_injection_is_deterministic_and_leaves_the_input_alone() -> None:
    table = synthetic_month()
    before = table.copy()
    a, fa = inject(table)
    b, fb = inject(table)
    pd.testing.assert_frame_equal(a, b)
    assert fa == fb
    pd.testing.assert_frame_equal(table, before)


def test_fault_windows_do_not_overlap() -> None:
    _, faults = inject(synthetic_month())
    for i, f in enumerate(faults):
        for g in faults[i + 1 :]:
            assert not overlaps(f, g.start, g.end), (f.id, g.id)


def test_row_faults_change_the_row_count_as_expected() -> None:
    table = synthetic_month()
    bad, _ = inject(table)
    assert len(bad) == len(table) + 24 - 6  # duplicated day, 6-hour gap
    t = pd.to_datetime(bad["time_utc"], utc=True)
    assert t.duplicated().sum() == 24 + 1  # the duplicated day + the shifted day's last hour
    assert np.isnan(bad["wx_ws100_b"]).sum() == 6
