"""Water-jug environment: reset / actions / step / verify."""

from __future__ import annotations

import random
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any

from .solver import action_names, apply_action, is_solvable, shortest_solution

# Larger / odd-mixed sizes push BFS depth up under a goal-jug constraint.
_CAPACITY_POOL = (3, 5, 7, 8, 9, 10, 11, 12, 13, 14)


@dataclass
class VerifyResult:
    status: str  # "PASS" | "FAIL"
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"status": self.status, "reasons": list(self.reasons)}


@dataclass
class State:
    seed: int
    capacities: tuple[int, ...]
    levels: list[int]
    target: int
    goal_jug: int
    trajectory: list[str] = field(default_factory=list)
    last_obs: dict[str, Any] = field(default_factory=dict)

    def snapshot(self) -> dict[str, Any]:
        return {
            "seed": self.seed,
            "capacities": list(self.capacities),
            "levels": list(self.levels),
            "target": self.target,
            "goal_jug": self.goal_jug,
            "trajectory": list(self.trajectory),
            "last_obs": deepcopy(self.last_obs),
        }


class WaterJugEnv:
    """Small discrete environment for filling jugs to a target volume."""

    MAX_STEPS = 50
    # Prefer hard puzzles so strong models still produce some FAILs.
    HARD_LEN = (8, 16)
    MID_LEN = (6, 12)
    # Extra steps allowed beyond the shortest BFS plan (0 = must be optimal).
    OPTIMAL_SLACK = 0

    def __init__(self) -> None:
        self.state: State | None = None

    def reset(self, seed: int) -> dict[str, Any]:
        """Create a solvable task. Same seed → same capacities/target/goal_jug."""
        rng = random.Random(seed)
        capacities, target, goal_jug = self._sample_task(rng)
        self.state = State(
            seed=seed,
            capacities=capacities,
            levels=[0] * len(capacities),
            target=target,
            goal_jug=goal_jug,
        )
        obs = self._observation("reset")
        self.state.last_obs = obs
        return obs

    def actions(self) -> list[str]:
        if self.state is None:
            raise RuntimeError("Call reset(seed) before actions().")
        return action_names(len(self.state.capacities))

    def step(self, action: str) -> dict[str, Any]:
        if self.state is None:
            raise RuntimeError("Call reset(seed) before step().")

        if len(self.state.trajectory) >= self.MAX_STEPS:
            obs = {
                **self._observation("step"),
                "ok": False,
                "error": f"exceeded max steps ({self.MAX_STEPS})",
            }
            self.state.last_obs = obs
            return obs

        nxt = apply_action(
            self.state.capacities, tuple(self.state.levels), action
        )
        if nxt is None:
            obs = {
                **self._observation("step"),
                "ok": False,
                "error": f"illegal action: {action!r}",
            }
            self.state.last_obs = obs
            return obs

        self.state.levels = list(nxt)
        self.state.trajectory.append(action)
        obs = {**self._observation("step"), "ok": True, "error": None}
        self.state.last_obs = obs
        return obs

    def apply_plan(self, actions: list[str]) -> dict[str, Any]:
        """Apply a full action list from a fresh reset of the current seed."""
        if self.state is None:
            raise RuntimeError("Call reset(seed) before apply_plan().")
        seed = self.state.seed
        self.reset(seed)
        last: dict[str, Any] = self.state.last_obs
        for action in actions:
            last = self.step(action)
            if not last.get("ok", False):
                break
        return last

    def verify(self, state: State | None = None) -> VerifyResult:
        """Code-based PASS/FAIL with explicit reasons (no subjective judging)."""
        st = state if state is not None else self.state
        if st is None:
            return VerifyResult("FAIL", ["no state: call reset(seed) first"])

        reasons: list[str] = []

        if len(st.capacities) < 2:
            reasons.append("need at least 2 jugs")

        if not (0 <= st.goal_jug < len(st.capacities)):
            reasons.append(f"invalid goal_jug {st.goal_jug}")

        if st.target < 0:
            reasons.append(f"target must be non-negative, got {st.target}")

        if st.capacities and st.target > max(st.capacities):
            reasons.append(
                f"target {st.target} exceeds largest jug {max(st.capacities)}"
            )

        if (
            0 <= st.goal_jug < len(st.capacities)
            and st.capacities[st.goal_jug] < st.target
        ):
            reasons.append(
                f"goal_jug {st.goal_jug} capacity {st.capacities[st.goal_jug]} "
                f"< target {st.target}"
            )

        if len(st.levels) != len(st.capacities):
            reasons.append(
                f"levels length {len(st.levels)} != capacities {len(st.capacities)}"
            )

        for i, (lvl, cap) in enumerate(zip(st.levels, st.capacities)):
            if not isinstance(lvl, int) or isinstance(lvl, bool):
                reasons.append(f"jug {i} level is not an int: {lvl!r}")
                continue
            if lvl < 0:
                reasons.append(f"jug {i} has negative level {lvl}")
            if lvl > cap:
                reasons.append(
                    f"jug {i} level {lvl} exceeds capacity {cap}"
                )

        if st.target != 0 and len(st.trajectory) == 0:
            reasons.append("empty trajectory but target is non-zero")

        if len(st.trajectory) > self.MAX_STEPS:
            reasons.append(
                f"trajectory longer than max steps ({self.MAX_STEPS})"
            )

        sim = [0] * len(st.capacities)
        for t, action in enumerate(st.trajectory):
            nxt = apply_action(st.capacities, tuple(sim), action)
            if nxt is None:
                reasons.append(f"illegal action at step {t}: {action!r}")
                break
            sim = list(nxt)
        else:
            if list(sim) != list(st.levels):
                reasons.append(
                    "final levels do not match re-simulated trajectory "
                    f"(claimed={list(st.levels)}, simulated={sim})"
                )

        if 0 <= st.goal_jug < len(st.levels):
            got = st.levels[st.goal_jug]
            if got != st.target:
                # Helpful signal when model hit target in the wrong jug.
                other_hits = [
                    i for i, lvl in enumerate(st.levels) if lvl == st.target
                ]
                if other_hits:
                    reasons.append(
                        f"goal_jug {st.goal_jug} has {got}, want {st.target}; "
                        f"target appears only in jug(s) {other_hits}"
                    )
                else:
                    reasons.append(
                        f"goal_jug {st.goal_jug} has {got}, want {st.target}; "
                        f"levels={list(st.levels)}"
                    )

        # Strong models often reach the volume with a long plan; require near-optimal length.
        ref = shortest_solution(st.capacities, st.target, goal_jug=st.goal_jug)
        if ref is not None:
            limit = len(ref) + self.OPTIMAL_SLACK
            if len(st.trajectory) > limit:
                reasons.append(
                    f"plan length {len(st.trajectory)} exceeds optimal budget "
                    f"{limit} (shortest={len(ref)}, slack={self.OPTIMAL_SLACK})"
                )

        if reasons:
            return VerifyResult("FAIL", reasons)
        return VerifyResult(
            "PASS",
            [
                f"jug_{st.goal_jug} contains exactly {st.target} liters "
                f"within optimal budget"
            ],
        )

    def reference_solution(self) -> list[str] | None:
        if self.state is None:
            raise RuntimeError("Call reset(seed) before reference_solution().")
        return shortest_solution(
            self.state.capacities,
            self.state.target,
            goal_jug=self.state.goal_jug,
        )

    def prompt_text(self) -> str:
        if self.state is None:
            raise RuntimeError("Call reset(seed) before prompt_text().")
        caps = ", ".join(
            f"jug_{i} capacity={c}" for i, c in enumerate(self.state.capacities)
        )
        acts = ", ".join(self.actions())
        g = self.state.goal_jug
        return (
            "You are solving a water-jug puzzle.\n"
            f"Jugs: {caps}. All start empty (0).\n"
            f"Goal: make jug_{g} contain exactly {self.state.target} liters "
            f"(other jugs may hold anything).\n"
            "Important: the verifier rejects plans that are longer than a shortest "
            "solution. Prefer a shortest correct plan; do not add extra steps.\n"
            f"Legal actions: {acts}.\n"
            "Rules: fill_i fills jug i from the tap; empty_i empties jug i; "
            "pour_i_j pours from jug i into jug j until i is empty or j is full.\n"
            "Return ONLY a JSON object with an 'actions' array of legal action strings "
            "that reaches the goal."
        )

    def _observation(self, event: str) -> dict[str, Any]:
        assert self.state is not None
        return {
            "event": event,
            "seed": self.state.seed,
            "capacities": list(self.state.capacities),
            "levels": list(self.state.levels),
            "target": self.state.target,
            "goal_jug": self.state.goal_jug,
            "steps_taken": len(self.state.trajectory),
            "actions": self.actions(),
        }

    def _sample_task(
        self, rng: random.Random
    ) -> tuple[tuple[int, ...], int, int]:
        """Sample a harder solvable instance (long BFS + designated goal jug)."""
        hard: list[tuple[tuple[int, ...], int, int, int]] = []
        mid: list[tuple[tuple[int, ...], int, int, int]] = []

        for _ in range(400):
            n = rng.choice([3, 3, 3, 2])
            caps_list = sorted(rng.sample(_CAPACITY_POOL, n))
            if n == 2 and caps_list[0] == caps_list[1]:
                continue
            capacities = tuple(caps_list)
            for target in range(1, max(capacities)):
                if target in capacities:
                    continue
                if not is_solvable(capacities, target):
                    continue
                for goal_jug, cap in enumerate(capacities):
                    if cap < target:
                        continue
                    sol = shortest_solution(
                        capacities, target, goal_jug=goal_jug
                    )
                    if sol is None:
                        continue
                    L = len(sol)
                    item = (capacities, target, goal_jug, L)
                    lo_h, hi_h = self.HARD_LEN
                    lo_m, hi_m = self.MID_LEN
                    if lo_h <= L <= hi_h:
                        hard.append(item)
                    elif lo_m <= L <= hi_m:
                        mid.append(item)

            if hard:
                break

        pool = hard or mid
        if pool:
            capacities, target, goal_jug, _ = rng.choice(pool)
            return capacities, target, goal_jug

        # Deterministic classic fallback (still goal-jug constrained).
        return (3, 5), 4, 1
