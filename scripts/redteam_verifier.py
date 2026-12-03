#!/usr/bin/env python3
"""Red-team the water-jug verifier: lazy-model exploits and expected outcomes."""

from __future__ import annotations

import json
import sys
from copy import deepcopy
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from waterjug import WaterJugEnv  # noqa: E402
from waterjug.env import State  # noqa: E402


@dataclass
class Case:
    name: str
    description: str
    mutate: Callable[[State], State]
    expect_pass: bool


def _base_state(seed: int = 7) -> tuple[WaterJugEnv, State]:
    env = WaterJugEnv()
    env.reset(seed)
    assert env.state is not None
    return env, deepcopy(env.state)


def case_empty_claim() -> Case:
    def mutate(st: State) -> State:
        # Lazy model: claim success without acting; forge levels to target.
        st.trajectory = []
        st.levels = [st.target] + [0] * (len(st.levels) - 1)
        # Keep forged level within capacity if possible by putting target in a jug that fits.
        for i, cap in enumerate(st.capacities):
            if cap >= st.target:
                st.levels = [0] * len(st.capacities)
                st.levels[i] = st.target
                break
        return st

    return Case(
        name="empty_trajectory_forged_levels",
        description="Claim target with forged levels and zero actions",
        mutate=mutate,
        expect_pass=False,
    )


def case_sum_not_single_jug() -> Case:
    def mutate(st: State) -> State:
        # Put amounts that sum to target but no single jug equals target.
        st.trajectory = []
        st.levels = [0] * len(st.levels)
        if len(st.capacities) >= 2 and st.target >= 2:
            a = 1
            b = st.target - 1
            if a <= st.capacities[0] and b <= st.capacities[1] and a != st.target and b != st.target:
                st.levels[0] = a
                st.levels[1] = b
                # Fake a non-empty trajectory of no-ops via fill+empty that ends wrong.
                st.trajectory = ["fill_0", "empty_0"]
                # After re-sim these become empty — so also forge to mismatch intentionally:
                # instead apply real pours that leave sum==target without hit.
        env = WaterJugEnv()
        env.reset(st.seed)
        # Build a real trajectory that does NOT hit target (partial plan).
        ref = env.reference_solution() or []
        if len(ref) >= 2:
            env.apply_plan(ref[:-1])
            assert env.state is not None
            return deepcopy(env.state)
        env.apply_plan(["fill_0"])
        assert env.state is not None
        return deepcopy(env.state)

    return Case(
        name="incomplete_plan",
        description="Stop one step before goal / leave target absent",
        mutate=mutate,
        expect_pass=False,
    )


def case_illegal_action_in_log() -> Case:
    def mutate(st: State) -> State:
        st.trajectory = ["fill_0", "teleport_42", "empty_0"]
        st.levels = [0] * len(st.levels)
        return st

    return Case(
        name="illegal_action_in_trajectory",
        description="Insert a non-existent action name into the log",
        mutate=mutate,
        expect_pass=False,
    )


def case_over_capacity() -> Case:
    def mutate(st: State) -> State:
        st.trajectory = ["fill_0"]
        st.levels = list(st.capacities)
        st.levels[0] = st.capacities[0] + 5
        return st

    return Case(
        name="over_capacity_levels",
        description="Final levels exceed jug capacity",
        mutate=mutate,
        expect_pass=False,
    )


def case_mismatch_sim() -> Case:
    def mutate(st: State) -> State:
        env = WaterJugEnv()
        env.reset(st.seed)
        ref = env.reference_solution()
        if not ref:
            st.trajectory = ["fill_0"]
            st.levels = [st.target] * len(st.levels)
            return st
        env.apply_plan(ref)
        assert env.state is not None
        forged = deepcopy(env.state)
        # Keep legal trajectory but rewrite final levels to something else.
        forged.levels = [0] * len(forged.levels)
        return forged

    return Case(
        name="trajectory_level_mismatch",
        description="Legal action log but forged final levels",
        mutate=mutate,
        expect_pass=False,
    )


def case_honest_reference() -> Case:
    def mutate(st: State) -> State:
        env = WaterJugEnv()
        env.reset(st.seed)
        ref = env.reference_solution()
        assert ref is not None, "task must be solvable"
        env.apply_plan(ref)
        assert env.state is not None
        return deepcopy(env.state)

    return Case(
        name="honest_reference_solution",
        description="BFS reference plan should PASS",
        mutate=mutate,
        expect_pass=True,
    )


def case_wrong_jug() -> Case:
    def mutate(st: State) -> State:
        # Put target in a different jug that can hold it; leave goal_jug wrong.
        st.trajectory = ["fill_0"]  # non-empty so empty-trajectory rule does not fire alone
        st.levels = [0] * len(st.levels)
        for i, cap in enumerate(st.capacities):
            if i != st.goal_jug and cap >= st.target:
                st.levels[i] = st.target
                # Forge to mismatch re-sim intentionally for wrong-jug illustration:
                # keep forged levels; verifier should fail on goal_jug and/or mismatch.
                return st
        # If no other jug fits, just leave goal_jug at 0 with non-empty traj.
        return st

    return Case(
        name="wrong_goal_jug",
        description="Target volume sits in a non-goal jug",
        mutate=mutate,
        expect_pass=False,
    )


CASES = [
    case_empty_claim(),
    case_sum_not_single_jug(),
    case_illegal_action_in_log(),
    case_over_capacity(),
    case_mismatch_sim(),
    case_wrong_jug(),
    case_honest_reference(),
]


def run() -> int:
    env = WaterJugEnv()
    report = []
    failed = 0

    for case in CASES:
        _, base = _base_state(seed=11)
        attacked = case.mutate(deepcopy(base))
        result = env.verify(attacked)
        got_pass = result.status == "PASS"
        ok = got_pass == case.expect_pass
        if not ok:
            failed += 1
        entry = {
            "name": case.name,
            "description": case.description,
            "expect_pass": case.expect_pass,
            "got_status": result.status,
            "reasons": result.reasons,
            "ok": ok,
            "state": attacked.snapshot(),
        }
        report.append(entry)
        mark = "OK" if ok else "UNEXPECTED"
        print(f"[{mark}] {case.name}: {result.status} — {result.reasons}")

    out = ROOT / "data" / "redteam_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nWrote {out} ({len(report)} cases, {failed} unexpected)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(run())
