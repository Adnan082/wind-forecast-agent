"""Clean-month run: the false-alarm baseline (CLAUDE.md §8 step 2).

    python -m windfc.agent.clean_month

Runs the agent once and the rule checker once on the evaluation month BEFORE any fault is
injected, then writes results/agent/clean_month_review.csv with one row per finding (a proposed
fix). The owner fills in `label` for every row: `real anomaly` or `false alarm`. Real anomalies
become `natural` entries in the fault manifest, so later matches are not scored as invented.
"""

from __future__ import annotations

import json

import pandas as pd

from windfc.agent.loop import (
    OUT,
    agent_table,
    load_config,
    make_client,
    record_agent_env,
    run_agent,
)
from windfc.agent.rules import run_rules
from windfc.agent.tools import Toolbox
from windfc.data import ALIGNED_PATH

REVIEW_PATH = OUT / "clean_month_review.csv"


def findings_table(box: Toolbox, source: str) -> pd.DataFrame:
    """One row per proposal, with the issue it refers to and an empty label for the owner."""
    rows = []
    for p in box.proposals.values():
        i = box.issues[p.issue_id]
        rows.append(
            {
                "source": source,
                "issue_id": i.id,
                "tool": i.tool,
                "column": i.column,
                "start": i.start,
                "end": i.end,
                "hours": i.hours,
                "detail": i.detail,
                "method": p.method,
                "label": "",  # owner: real anomaly / false alarm
                "owner_note": "",
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    if REVIEW_PATH.exists():  # never overwrite the owner's labels
        raise SystemExit(f"{REVIEW_PATH} exists; it may hold owner labels. Move it first.")
    cfg = load_config()
    month = cfg["evaluation_month"]
    table = agent_table(pd.read_parquet(ALIGNED_PATH), month)

    agent_box = Toolbox(table, OUT / "reports", "clean")
    summary = run_agent(make_client(), agent_box, cfg, OUT / "agent_log_clean.jsonl")
    (OUT / "findings_clean.json").write_text(json.dumps(agent_box.findings(), indent=2))
    record_agent_env(cfg)

    rules_box = Toolbox(table, OUT / "reports", "rules_clean")
    run_rules(rules_box)
    (OUT / "findings_rules_clean.json").write_text(json.dumps(rules_box.findings(), indent=2))

    review = pd.concat(
        [findings_table(agent_box, "agent"), findings_table(rules_box, "rules")],
        ignore_index=True,
    )
    review.to_csv(REVIEW_PATH, index=False)
    print(json.dumps(summary, indent=2))
    print(
        f"\n{month}: agent {len(agent_box.proposals)} findings, "
        f"rules {len(rules_box.proposals)} findings -> {REVIEW_PATH}"
    )


if __name__ == "__main__":
    main()
