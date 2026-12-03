#!/usr/bin/env python3
"""Generate → verify → filter a synthetic water-jug dataset (Claude CLI by default)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from waterjug import WaterJugEnv  # noqa: E402
from waterjug.codex_agent import (  # noqa: E402
    ClaudeAgent,
    CodexAgent,
    HeuristicAgent,
    ReferenceAgent,
)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--n", type=int, default=10, help="number of tasks (seeds)")
    p.add_argument("--k", type=int, default=2, help="attempts per task")
    p.add_argument("--seed-start", type=int, default=1, help="first task seed")
    p.add_argument(
        "--agent",
        choices=("claude", "codex", "reference", "heuristic"),
        default="claude",
        help="claude = Claude Code CLI (default); codex = Codex CLI; heuristic/reference = local",
    )
    p.add_argument(
        "--model",
        type=str,
        default=None,
        help="model override (Claude default: sonnet = Sonnet 5.5; Codex: config model id)",
    )
    p.add_argument(
        "--effort",
        type=str,
        default="low",
        choices=("low", "medium", "high", "xhigh", "max"),
        help="Claude CLI --effort (default: low)",
    )
    p.add_argument("--timeout", type=int, default=120, help="per-call timeout seconds")
    p.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "data",
        help="directory for jsonl + stats",
    )
    p.add_argument(
        "--max-fail-keep",
        type=int,
        default=50,
        help="max FAIL samples to keep for illustration",
    )
    return p.parse_args()


def run_one(
    seed: int,
    attempt: int,
    agent_name: str,
    llm: ClaudeAgent | CodexAgent | None,
    ref_agent: ReferenceAgent,
    heuristic: HeuristicAgent,
) -> dict[str, Any]:
    env = WaterJugEnv()
    env.reset(seed)
    prompt = env.prompt_text()
    ref = env.reference_solution()

    t0 = time.time()
    if agent_name == "reference":
        agent_out = ref_agent.propose_for_seed(seed)
        model_name = "bfs-reference"
    elif agent_name == "heuristic":
        agent_out = heuristic.propose_for_seed(seed, attempt=attempt)
        model_name = "local-heuristic"
    else:
        assert llm is not None
        agent_out = llm.propose(prompt)
        model_name = getattr(llm, "model", None) or f"{agent_name}-default"
    elapsed = time.time() - t0

    actions = agent_out.actions
    apply_info: dict[str, Any]
    if agent_out.parse_error and not actions:
        apply_info = {"ok": False, "error": agent_out.parse_error}
    else:
        apply_info = env.apply_plan(actions)

    assert env.state is not None
    verdict = env.verify(env.state)

    return {
        "task_id": f"seed-{seed}",
        "seed": seed,
        "attempt": attempt,
        "agent": agent_name,
        "model": model_name,
        "effort": getattr(llm, "effort", None) if agent_name == "claude" else None,
        "capacities": list(env.state.capacities),
        "target": env.state.target,
        "goal_jug": env.state.goal_jug,
        "reference_len": None if ref is None else len(ref),
        "prompt": prompt,
        "proposed_actions": actions,
        "agent_returncode": agent_out.returncode,
        "agent_parse_error": agent_out.parse_error,
        "agent_stderr_tail": (agent_out.stderr or "")[-500:],
        "raw_text": agent_out.raw_text,
        "apply": apply_info,
        "final_levels": list(env.state.levels),
        "trajectory": list(env.state.trajectory),
        "verify": verdict.to_dict(),
        "elapsed_sec": round(elapsed, 3),
        "ts": datetime.now(timezone.utc).isoformat(),
    }


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def summarize(rows: list[dict[str, Any]], args: argparse.Namespace) -> dict[str, Any]:
    pass_rows = [r for r in rows if r["verify"]["status"] == "PASS"]
    fail_rows = [r for r in rows if r["verify"]["status"] != "PASS"]
    reason_counter: Counter[str] = Counter()
    for r in fail_rows:
        for reason in r["verify"].get("reasons") or ["(no reason)"]:
            reason_counter[reason] += 1

    tasks_with_pass = {r["seed"] for r in pass_rows}
    tasks_with_fail = {r["seed"] for r in fail_rows}
    both = tasks_with_pass & tasks_with_fail

    model_label = args.model
    if not model_label:
        model_label = {
            "claude": "sonnet",
            "codex": "codex-cli-default",
            "heuristic": "local-heuristic",
            "reference": "bfs-reference",
        }.get(args.agent, args.agent)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "agent": args.agent,
        "model": model_label,
        "effort": args.effort if args.agent == "claude" else None,
        "N": args.n,
        "k": args.k,
        "seed_start": args.seed_start,
        "total_attempts": len(rows),
        "pass_count": len(pass_rows),
        "fail_count": len(fail_rows),
        "tasks_with_at_least_one_pass": len(tasks_with_pass),
        "tasks_with_both_pass_and_fail": len(both),
        "fail_reasons": dict(reason_counter.most_common()),
        "command_to_recount": (
            f"python scripts/summarize_stats.py --pass data/kept_pass.jsonl "
            f"--fail data/rejected_fail.jsonl --all data/all_attempts.jsonl"
        ),
    }


def _backup_existing(out_dir: Path) -> Path | None:
    """Copy previous jsonl/stats aside so a new run does not silently erase mixed FAIL sets."""
    watch = (
        "all_attempts.jsonl",
        "kept_pass.jsonl",
        "rejected_fail.jsonl",
        "stats.json",
    )
    if not any((out_dir / name).is_file() for name in watch):
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = out_dir / f"backup_{stamp}"
    backup.mkdir(parents=True, exist_ok=True)
    for name in watch:
        src = out_dir / name
        if src.is_file():
            backup.joinpath(name).write_bytes(src.read_bytes())
    print(f"Backed up previous dataset to {backup}", flush=True)
    return backup


def main() -> int:
    args = parse_args()
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    _backup_existing(out_dir)

    llm: ClaudeAgent | CodexAgent | None = None
    if args.agent == "claude":
        llm = ClaudeAgent(
            model=args.model or "sonnet",
            effort=args.effort,
            timeout_sec=args.timeout,
        )
    elif args.agent == "codex":
        llm = CodexAgent(model=args.model, timeout_sec=args.timeout)

    ref_agent = ReferenceAgent(WaterJugEnv)
    heuristic = HeuristicAgent(WaterJugEnv)

    rows: list[dict[str, Any]] = []
    seeds = list(range(args.seed_start, args.seed_start + args.n))
    total = args.n * args.k
    idx = 0
    for seed in seeds:
        for attempt in range(1, args.k + 1):
            idx += 1
            print(f"[{idx}/{total}] seed={seed} attempt={attempt} agent={args.agent}", flush=True)
            row = run_one(seed, attempt, args.agent, llm, ref_agent, heuristic)
            status = row["verify"]["status"]
            print(
                f"  -> {status}; actions={row['proposed_actions']}; "
                f"elapsed={row['elapsed_sec']}s; reasons={row['verify']['reasons']}",
                flush=True,
            )
            rows.append(row)

    pass_rows = [r for r in rows if r["verify"]["status"] == "PASS"]
    fail_rows = [r for r in rows if r["verify"]["status"] != "PASS"][: args.max_fail_keep]
    stats = summarize(rows, args)

    write_jsonl(out_dir / "all_attempts.jsonl", rows)
    write_jsonl(out_dir / "kept_pass.jsonl", pass_rows)
    write_jsonl(out_dir / "rejected_fail.jsonl", fail_rows)
    (out_dir / "stats.json").write_text(
        json.dumps(stats, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(json.dumps(stats, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
