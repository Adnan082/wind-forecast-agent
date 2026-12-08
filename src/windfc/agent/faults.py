"""Inject known faults into the uncleaned evaluation month, with a manifest of truth (§8 step 3).

    python -m windfc.agent.faults

10 core faults + 2 held-out faults. The held-out faults (11, 12) were written on 2026-12-08 AFTER
rules.py was frozen, and no rule targets them. Faults are placed by day of the month, on days that
do not overlap each other or the days the owner reviewed in the clean-month run.

The manifest records, for each fault, its time window, the column it touches and which tools can
reveal it. Real anomalies from results/agent/clean_month_review.csv are added as `natural`, so a
finding that matches one is not scored as invented.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

import pandas as pd

from windfc.agent.loop import OUT, agent_table, load_config
from windfc.data import ALIGNED_PATH, ROOT

MANIFEST_PATH = OUT / "fault_manifest.json"
FAULTED_PATH = ROOT / "data" / "interim" / "faulted_eval_month.parquet"
REVIEW_PATH = OUT / "clean_month_review.csv"
GEN = "gen_wind_mw"
H = pd.Timedelta(hours=1)
# Issue.tool (tools.py) -> the tool name the agent calls.
TOOL_NAME = {
    "gap": "find_gaps",
    "range": "check_range",
    "flatline": "find_flatlines",
    "relationship": "check_relationship",
}


@dataclass
class Fault:
    id: str
    set: str  # core | held_out | natural
    name: str
    column: str | None
    start: str  # UTC, inclusive
    end: str  # UTC, inclusive
    detectable_by: list[str]
    description: str


def _fmt(t: pd.Timestamp) -> str:
    return f"{t:%Y-%m-%d %H:%M}"


def inject(table: pd.DataFrame) -> tuple[pd.DataFrame, list[Fault]]:
    """Return a faulted copy of a clean month table (time_utc column) and the manifest.

    Pure and deterministic: the same table always gives the same faults.
    """
    t0 = pd.to_datetime(table["time_utc"], utc=True).min().floor("D")
    wind = [c for c in table.columns if c.startswith("wx_ws100_")]
    cap = float(table["capacity_mw"].max())
    clean = table.copy()
    out = table.copy()
    t = pd.to_datetime(out["time_utc"], utc=True)
    faults: list[Fault] = []

    def day(n: int, hour: int = 0) -> pd.Timestamp:  # n = day of month, 1-based
        return t0 + pd.Timedelta(days=n - 1, hours=hour)

    def add(fid, fset, name, column, start, end, tools, desc):
        faults.append(Fault(fid, fset, name, column, _fmt(start), _fmt(end), tools, desc))

    def rows(start, end):
        return (t >= start) & (t <= end)

    # ---- value faults (timestamps unchanged) -------------------------------------------------
    s, e = day(1), day(2, 23)  # 10: level step for 2 days
    m = rows(s, e)
    offset = -0.6 * float(clean.loc[m, GEN].mean())
    out.loc[m, GEN] = clean.loc[m, GEN] + offset
    add(
        "F10",
        "core",
        "step change in level for 2 days",
        GEN,
        s,
        e,
        ["check_relationship"],
        f"generation shifted by a constant {offset:,.0f} MW for 48 h (stuck offset)",
    )

    s, e = day(7, 8), day(7, 19)  # 3: 12-hour flatline
    m = rows(s, e)
    out.loc[m, GEN] = float(clean.loc[m, GEN].iloc[0])
    add(
        "F03",
        "core",
        "12-hour flatline",
        GEN,
        s,
        e,
        ["find_flatlines"],
        "generation stuck at its 08:00 value for 12 h",
    )

    s = e = day(9, 14)  # 4: spike
    out.loc[rows(s, e), GEN] = 3 * cap
    add(
        "F04",
        "core",
        "spike to 3x installed capacity",
        GEN,
        s,
        e,
        ["check_range"],
        f"one hour set to {3 * cap:,.0f} MW",
    )

    s, e = day(10, 2), day(10, 4)  # 5: negative values
    m = rows(s, e)
    out.loc[m, GEN] = -clean.loc[m, GEN].abs()
    add(
        "F05",
        "core",
        "negative values (3 hours)",
        GEN,
        s,
        e,
        ["check_range"],
        "sign flipped for 3 h",
    )

    s, e = day(18), day(18, 23)  # 7: kW instead of MW
    m = rows(s, e)
    out.loc[m, GEN] = clean.loc[m, GEN] * 1000
    add(
        "F07",
        "core",
        "one day in kW instead of MW",
        GEN,
        s,
        e,
        ["check_range", "check_relationship"],
        "generation x1000 for one day",
    )

    s, e = day(22), day(22, 23)  # 8: wind speed zero at one point while generation is high
    out.loc[rows(s, e), wind[0]] = 0.0
    add(
        "F08",
        "core",
        "wind speed 0 at one point for a day",
        wind[0],
        s,
        e,
        ["find_flatlines", "check_relationship"],
        f"{wind[0]} set to 0 m/s for 24 h",
    )

    s, e = day(26, 12), day(26, 17)  # 9: a weather point missing for 6 hours
    out.loc[rows(s, e), wind[1]] = float("nan")
    add(
        "F09",
        "core",
        "missing weather point for 6 hours",
        wind[1],
        s,
        e,
        ["find_gaps"],
        f"{wind[1]} null for 6 h",
    )

    # ---- held-out faults (written after rules.py was frozen) ---------------------------------
    s, e = day(29), day(30, 23)  # 11: block copied from another week
    src = rows(day(17), day(18, 23))
    out.loc[rows(s, e), GEN] = clean.loc[src, GEN].to_numpy()
    add(
        "F11",
        "held_out",
        "2-day block copied from another week",
        GEN,
        s,
        e,
        ["check_relationship"],
        "generation for days 29-30 replaced by days 17-18 (clean values)",
    )

    s, e = day(11, 10), day(11, 15)  # 12: generation halved for 6 hours
    m = rows(s, e)
    out.loc[m, GEN] = clean.loc[m, GEN] * 0.5
    add(
        "F12",
        "held_out",
        "generation halved for 6 hours",
        GEN,
        s,
        e,
        ["check_relationship"],
        "generation x0.5 for 6 h; values stay plausible",
    )

    # ---- timestamp faults, applied last --------------------------------------------------------
    s, e = day(14), day(14, 23)  # 6: one day shifted by an hour
    out.loc[rows(s, e), "time_utc"] = out.loc[rows(s, e), "time_utc"] + H
    add(
        "F06",
        "core",
        "one-hour timestamp shift for a day",
        None,
        s,
        e + H,
        ["find_gaps"],
        "every timestamp of the day moved 1 h later: 00:00 missing, next 00:00 duplicated",
    )

    s, e = day(5), day(5, 23)  # 2: duplicated day
    dup = out[rows(s, e)]
    out = pd.concat([out, dup])
    add("F02", "core", "duplicated day", None, s, e, ["find_gaps"], "a day's 24 rows appear twice")

    s, e = day(3, 6), day(3, 11)  # 1: 6-hour gap
    now = pd.to_datetime(out["time_utc"], utc=True)
    out = out[~((now >= s) & (now <= e))]
    add("F01", "core", "6-hour gap", None, s, e, ["find_gaps"], "6 hourly rows removed")

    out = out.sort_values("time_utc", kind="mergesort").reset_index(drop=True)
    return out, sorted(faults, key=lambda f: f.id)


def natural_entries(review: pd.DataFrame) -> list[Fault]:
    """Real anomalies the owner labelled in the clean-month review."""
    real = review[review["label"] == "real anomaly"].drop_duplicates(["start", "end"])
    return [
        Fault(
            f"N{i:02d}",
            "natural",
            "real anomaly",
            r.column,
            r.start,
            r.end,
            [r.tool if r.tool != "relationship" else "check_relationship"],
            r.owner_note,
        )
        for i, r in enumerate(real.itertuples(), start=1)
    ]


def overlaps(fault: Fault, start: str, end: str) -> bool:
    """True when a finding's window [start, end] overlaps the fault's window."""
    return pd.Timestamp(start) <= pd.Timestamp(fault.end) and pd.Timestamp(end) >= pd.Timestamp(
        fault.start
    )


def main() -> None:
    cfg = load_config()
    table = agent_table(pd.read_parquet(ALIGNED_PATH), cfg["evaluation_month"])
    faulted, faults = inject(table)
    review = pd.read_csv(REVIEW_PATH, dtype=str).fillna("")
    if (review["label"] == "").any():
        raise SystemExit("clean_month_review.csv has unlabelled rows; the owner labels them first")
    manifest = {
        "evaluation_month": cfg["evaluation_month"],
        "rows_clean": len(table),
        "rows_faulted": len(faulted),
        "faults": [asdict(f) for f in faults + natural_entries(review)],
    }
    FAULTED_PATH.parent.mkdir(parents=True, exist_ok=True)
    faulted.to_parquet(FAULTED_PATH)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2))
    for f in manifest["faults"]:
        print(f"{f['id']} {f['set']:8} {f['start']} -> {f['end']}  {f['name']}")


if __name__ == "__main__":
    main()
