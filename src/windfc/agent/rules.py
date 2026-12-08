"""Rule-based checker: the baseline the agent is compared with (CLAUDE.md §8).

ANSWER-KEY-INFORMED: written by someone who knows the 10 core faults, so every rule below targets
one of them. It is a reference, not a fair competitor (ADR-011). It uses the same tools as the
agent, with fixed arguments, so the two are scored on the same issue records.

FROZEN on 2026-12-08, before the held-out faults (11, 12) were written. Do not change the rules
after that; the held-out faults measure what fixed rules miss.
"""

from __future__ import annotations

from windfc.agent.tools import MAX_INTERPOLATE_HOURS, Toolbox

FLATLINE_HOURS = 6  # core fault 3 (12 h flatline) and 8 (wind speed stuck at 0 for a day)
WIND_MAX_MS = 60.0  # no 100 m forecast in GB comes near this


def run_rules(box: Toolbox) -> dict:
    """Apply every rule to the toolbox's table; issues and proposals are recorded in `box`."""
    target = "gen_wind_mw"
    wind = [c for c in box.table.columns if c.startswith("wx_ws100_")]
    capacity = float(box.table["capacity_mw"].max())

    # Faults 1, 2, 6 (timestamps) and 9 (missing weather values).
    gaps = box.find_gaps()
    # Faults 4, 5, 7: generation cannot be negative or above installed capacity.
    ranges = [box.check_range(target, 0.0, capacity)]
    ranges += [box.check_range(c, 0.0, WIND_MAX_MS) for c in wind]
    # Faults 3 and 8: values that do not change for hours.
    flats = [box.find_flatlines(c, FLATLINE_HOURS) for c in [target, *wind]]
    # Fault 10: a level shift shows up as generation far from what the wind usually gives.
    rel = box.check_relationship(target, "wx_ws100_mean")

    for issue in list(box.issues.values()):
        if issue.tool == "range":
            method = "drop"  # physically impossible values
        elif issue.tool == "gap" and issue.column and issue.hours <= MAX_INTERPOLATE_HOURS:
            method = "interpolate_linear"
        elif issue.tool == "relationship" and "level" not in issue.detail:
            continue  # only a level break is a rule; correlation and timing misses are common
        else:
            method = "flag_only"
        box.propose_fix(issue.id, method)

    return {"gaps": gaps, "ranges": ranges, "flatlines": flats, "relationship": rel}
