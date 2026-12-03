#!/usr/bin/env python3
"""Re-run verifier on existing attempts (no LLM calls) and rewrite filtered files."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from waterjug import WaterJugEnv  # noqa: E402
from waterjug.env import State  # noqa: E402


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--all",
        type=Path,
        default=ROOT / "data" / "all_attempts.jsonl",
    )
    p.add_argument("--out-dir", type=Path, default=ROOT / "data")
    p.add_argument("--max-fail-keep", type=int, default=50)
    args = p.parse_args()

    rows = load_jsonl(args.all)
    env = WaterJugEnv()
    updated: list[dict[str, Any]] = []

    for row in rows:
        caps = tuple(row["capacities"])
        target = int(row["target"])
        goal_jug = int(row.get("goal_jug", 0))
        trajectory = list(row.get("trajectory") or row.get("proposed_actions") or [])
        levels = list(row.get("final_levels") or [0] * len(caps))
        st = State(
            seed=int(row["seed"]),
            capacities=caps,
            levels=levels,
            target=target,
            goal_jug=goal_jug,
            trajectory=trajectory,
        )
        verdict = env.verify(st)
        row = dict(row)
        row["verify"] = verdict.to_dict()
        row["reverified_at"] = datetime.now(timezone.utc).isoformat()
        updated.append(row)
        print(
            f"seed={row['seed']} attempt={row['attempt']}: {verdict.status} "
            f"len={len(trajectory)} reasons={verdict.reasons}"
        )

    pass_rows = [r for r in updated if r["verify"]["status"] == "PASS"]
    fail_rows = [r for r in updated if r["verify"]["status"] != "PASS"]
    reasons: Counter[str] = Counter()
    for r in fail_rows:
        for reason in r["verify"].get("reasons") or []:
            reasons[reason] += 1

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    write_jsonl(out / "all_attempts.jsonl", updated)
    write_jsonl(out / "kept_pass.jsonl", pass_rows)
    write_jsonl(out / "rejected_fail.jsonl", fail_rows[: args.max_fail_keep])

    stats = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": "reverify_dataset.py",
        "total_attempts": len(updated),
        "pass_count": len(pass_rows),
        "fail_count": len(fail_rows),
        "tasks_with_at_least_one_pass": len({r["seed"] for r in pass_rows}),
        "tasks_with_both_pass_and_fail": len(
            {r["seed"] for r in pass_rows} & {r["seed"] for r in fail_rows}
        ),
        "fail_reasons": dict(reasons.most_common()),
        "command_to_recount": (
            "python scripts/summarize_stats.py --pass data/kept_pass.jsonl "
            "--fail data/rejected_fail.jsonl --all data/all_attempts.jsonl"
        ),
    }
    (out / "stats.json").write_text(
        json.dumps(stats, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(stats, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
