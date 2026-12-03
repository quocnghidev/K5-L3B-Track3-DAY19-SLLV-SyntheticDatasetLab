#!/usr/bin/env python3
"""Recount PASS/FAIL stats from dataset jsonl files (reproducible numbers)."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(path)
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise SystemExit(f"{path}:{line_no}: invalid JSON: {exc}") from exc
    return rows


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pass", dest="pass_path", type=Path, required=True)
    p.add_argument("--fail", dest="fail_path", type=Path, required=True)
    p.add_argument(
        "--all",
        dest="all_path",
        type=Path,
        default=None,
        help="optional all_attempts.jsonl for total generated count",
    )
    args = p.parse_args()

    pass_rows = load_jsonl(args.pass_path)
    fail_rows = load_jsonl(args.fail_path)
    all_rows = load_jsonl(args.all_path) if args.all_path else None

    # Sanity: every kept PASS must actually be PASS.
    bad_pass = [r for r in pass_rows if r.get("verify", {}).get("status") != "PASS"]
    bad_fail = [r for r in fail_rows if r.get("verify", {}).get("status") == "PASS"]
    if bad_pass or bad_fail:
        print("ERROR: label mismatch in files", file=sys.stderr)
        print(f"  non-PASS in pass file: {len(bad_pass)}", file=sys.stderr)
        print(f"  PASS in fail file: {len(bad_fail)}", file=sys.stderr)
        return 1

    reasons: Counter[str] = Counter()
    for r in fail_rows:
        for reason in r.get("verify", {}).get("reasons") or ["(no reason)"]:
            reasons[reason] += 1

    total = len(all_rows) if all_rows is not None else len(pass_rows) + len(fail_rows)
    print("=== LAB19 recount ===")
    print(f"total_generated (from {'all' if all_rows is not None else 'pass+fail'}): {total}")
    print(f"kept_pass: {len(pass_rows)}")
    print(f"kept_fail_samples: {len(fail_rows)}")
    if all_rows is not None:
        true_fail = sum(1 for r in all_rows if r.get("verify", {}).get("status") != "PASS")
        true_pass = sum(1 for r in all_rows if r.get("verify", {}).get("status") == "PASS")
        print(f"all_attempts PASS: {true_pass}")
        print(f"all_attempts FAIL: {true_fail}")
    print("fail_reasons (in rejected_fail.jsonl):")
    for reason, count in reasons.most_common():
        print(f"  {count:4d}  {reason}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
