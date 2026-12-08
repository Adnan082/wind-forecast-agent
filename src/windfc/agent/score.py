"""Score agent runs and the rule checker against the fault manifest (CLAUDE.md §8 steps 4-6).

    python -m windfc.agent.score

A finding = a proposed fix (any method). Rules:
- A fault is FOUND by a source if one of its findings overlaps the fault's window and comes from
  a tool listed in the manifest as able to reveal it.
- A match is BY CHANCE if it comes only from check_relationship findings that the same call also
  raises on the clean table for the same day (ADR-019: single-point wind checks flag some fault
  days without any fault). Chance matches are reported, but not counted as found.
- Each finding is labelled: fault (matches a core or held-out fault), natural (matches a real
  anomaly from the owner's clean-month review), or invented (matches nothing).
- A WRONG FIX is a drop or interpolation that would change rows outside every fault window, or a
  drop of duplicated timestamps (it deletes the original rows too).

The rule checker is ANSWER-KEY-INFORMED (ADR-011): its author knew the core faults.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

from windfc.agent.faults import FAULTED_PATH, MANIFEST_PATH, TOOL_NAME, Fault, overlaps
from windfc.agent.loop import OUT, agent_table, load_config
from windfc.agent.rules import run_rules
from windfc.agent.tools import Toolbox
from windfc.data import ALIGNED_PATH

RULES_LABEL = "rules (answer-key-informed)"
REL_DETAIL = re.compile(r"^(\S+) vs (\S+) breaks on (\d{4}-\d{2}-\d{2})")


def load_manifest(path: Path = MANIFEST_PATH) -> list[Fault]:
    return [Fault(**f) for f in json.loads(path.read_text())["faults"]]


def findings_frame(findings: dict) -> pd.DataFrame:
    """One row per proposal, joined to its issue."""
    issues = {i["id"]: i for i in findings["issues"]}
    rows = [
        {**issues[p["issue_id"]], "proposal_id": p["id"], "method": p["method"]}
        for p in findings["proposals"]
    ]
    cols = ["proposal_id", "id", "tool", "column", "start", "end", "hours", "detail", "method"]
    return pd.DataFrame(rows, columns=cols)


def clean_flags(clean: pd.DataFrame, details: pd.Series) -> set[tuple[str, str, str]]:
    """(target, feature, day) for every relationship flag the same calls raise on clean data."""
    calls = {m.group(1, 2) for d in details if (m := REL_DETAIL.match(d))}
    flagged = set()
    for target, feature in calls:
        out = Toolbox(clean, Path(".")).check_relationship(target, feature)
        flagged |= {(target, feature, i["day"]) for i in out.get("items", [])}
    return flagged


def is_chance(row: pd.Series, clean_flagged: set[tuple[str, str, str]]) -> bool:
    m = REL_DETAIL.match(row["detail"]) if row["tool"] == "relationship" else None
    return bool(m) and (m.group(1), m.group(2), m.group(3)) in clean_flagged


def wrong_fix(row: pd.Series, faults: list[Fault], times: pd.Series) -> bool:
    if row["method"] == "flag_only":
        return False
    if row["method"] == "drop" and "more than once" in row["detail"]:
        return True  # dropping duplicated timestamps removes the original rows as well
    s, e = pd.Timestamp(row["start"], tz="UTC"), pd.Timestamp(row["end"], tz="UTC")
    touched = times[(times >= s) & (times <= e)]
    inside = pd.Series(False, index=touched.index)
    for f in faults:
        if f.set in ("core", "held_out"):
            fs, fe = pd.Timestamp(f.start, tz="UTC"), pd.Timestamp(f.end, tz="UTC")
            inside |= (touched >= fs) & (touched <= fe)
    return bool((~inside).any())


def score_source(
    findings: dict, faults: list[Fault], faulted: pd.DataFrame, clean: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Label every finding, and give every fault an outcome: found / chance / missed."""
    df = findings_frame(findings)
    times = pd.to_datetime(faulted["time_utc"], utc=True)
    flagged = clean_flags(clean, df.loc[df.tool == "relationship", "detail"])
    df["chance"] = [is_chance(r, flagged) for _, r in df.iterrows()]
    df["wrong_fix"] = [wrong_fix(r, faults, times) for _, r in df.iterrows()]

    outcome: dict[str, str] = {}
    label = pd.Series("invented", index=df.index)
    matched_fault = pd.Series("", index=df.index)
    for f in faults:
        hit = df.apply(lambda r, f=f: overlaps(f, r["start"], r["end"]), axis=1).astype(bool)
        if f.set == "natural":
            label[hit & (label == "invented")] = "natural"
            matched_fault[hit & (matched_fault == "")] = f.id
            continue
        tool_ok = df["tool"].map(TOOL_NAME).apply(lambda t, f=f: t in f.detectable_by)
        valid = hit & tool_ok.astype(bool)
        label[hit] = "fault"
        matched_fault[hit] = [",".join(x for x in (m, f.id) if x) for m in matched_fault[hit]]
        if (valid & ~df["chance"]).any():
            outcome[f.id] = "found"
        elif valid.any():
            outcome[f.id] = "chance"
        else:
            outcome[f.id] = "missed"
    df["label"] = label
    df["matches"] = matched_fault
    return df, outcome


def summarise(name: str, df: pd.DataFrame, outcome: dict[str, str], faults: list[Fault]) -> dict:
    row: dict = {"source": name, "findings": len(df)}
    for fset in ("core", "held_out"):
        ids = [f.id for f in faults if f.set == fset]
        for o in ("found", "chance", "missed"):
            row[f"{fset}_{o}"] = sum(outcome[i] == o for i in ids)
        row[f"{fset}_total"] = len(ids)
    row["natural"] = int((df["label"] == "natural").sum())
    row["invented"] = int((df["label"] == "invented").sum())
    row["wrong_fixes"] = int(df["wrong_fix"].sum())
    return row


def run_stats(run: str) -> dict:
    log = OUT / f"agent_log_{run}.jsonl"
    events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    s = next(e for e in events if e["event"] == "summary")
    return {
        "stop_reason": s["stop_reason"],
        "steps": s["steps"],
        "tool_calls": s["tool_calls"],
        "input_tokens": s["usage"].get("input_tokens", 0),
        "output_tokens": s["usage"].get("output_tokens", 0),
    }


def main() -> None:
    cfg = load_config()
    faults = load_manifest()
    faulted = pd.read_parquet(FAULTED_PATH)
    clean = agent_table(pd.read_parquet(ALIGNED_PATH), cfg["evaluation_month"])
    review = pd.read_csv(OUT / "clean_month_review.csv", dtype=str).fillna("")
    false_alarms = review[review["label"] == "false alarm"].groupby("source").size()

    rules_box = Toolbox(faulted, OUT / "reports", "rules")
    run_rules(rules_box)
    (OUT / "findings_rules.json").write_text(json.dumps(rules_box.findings(), indent=2))

    sources = {f"run{n}": f"run{n}" for n in range(1, cfg["runs"] + 1)}
    summaries, detection, scored = [], {}, []
    for name, run in [*sources.items(), (RULES_LABEL, "rules")]:
        findings = json.loads((OUT / f"findings_{run}.json").read_text())
        df, outcome = score_source(findings, faults, faulted, clean)
        row = summarise(name, df, outcome, faults)
        kind = "rules" if run == "rules" else "agent"
        row["clean_month_false_alarms"] = int(false_alarms.get(kind, 0))
        if run != "rules":
            row |= run_stats(run)
        summaries.append(row)
        detection[name] = outcome
        scored.append(df.assign(source=name))

    scores = pd.DataFrame(summaries)
    scores.to_csv(OUT / "scores.csv", index=False)

    det = pd.DataFrame(detection)
    det.index.name = "fault"
    meta = pd.DataFrame([{"fault": f.id, "set": f.set, "name": f.name} for f in faults])
    det = meta.set_index("fault").join(det, how="inner")
    runs = list(sources)
    det["agent_runs_found"] = (det[runs] == "found").sum(axis=1).astype(str) + f"/{len(runs)}"
    det.to_csv(OUT / "fault_detection.csv")

    pd.concat(scored).to_csv(OUT / "findings_scored.csv", index=False)
    print(scores.to_string(index=False))
    print()
    print(det.to_string())


if __name__ == "__main__":
    main()
