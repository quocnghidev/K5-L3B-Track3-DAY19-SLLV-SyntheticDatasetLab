"""BFS reference solver for the water-jug puzzle."""

from __future__ import annotations

from collections import deque
from math import gcd
from typing import Iterable


def action_names(n: int) -> list[str]:
    names: list[str] = []
    for i in range(n):
        names.append(f"fill_{i}")
        names.append(f"empty_{i}")
    for i in range(n):
        for j in range(n):
            if i != j:
                names.append(f"pour_{i}_{j}")
    return names


def apply_action(
    capacities: tuple[int, ...], levels: tuple[int, ...], action: str
) -> tuple[int, ...] | None:
    parts = action.split("_")
    if not parts:
        return None
    n = len(capacities)
    levels_list = list(levels)

    try:
        if parts[0] == "fill" and len(parts) == 2:
            i = int(parts[1])
            if not (0 <= i < n):
                return None
            levels_list[i] = capacities[i]
            return tuple(levels_list)
        if parts[0] == "empty" and len(parts) == 2:
            i = int(parts[1])
            if not (0 <= i < n):
                return None
            levels_list[i] = 0
            return tuple(levels_list)
        if parts[0] == "pour" and len(parts) == 3:
            i, j = int(parts[1]), int(parts[2])
            if not (0 <= i < n and 0 <= j < n) or i == j:
                return None
            move = min(levels_list[i], capacities[j] - levels_list[j])
            levels_list[i] -= move
            levels_list[j] += move
            return tuple(levels_list)
    except ValueError:
        return None
    return None


def reachable_target(capacities: Iterable[int], target: int) -> bool:
    caps = tuple(capacities)
    if target < 0 or target > max(caps):
        return False
    g = 0
    for c in caps:
        g = gcd(g, c)
    return g != 0 and target % g == 0


def is_solvable(
    capacities: tuple[int, ...],
    target: int,
    goal_jug: int | None = None,
) -> bool:
    if not reachable_target(capacities, target):
        return False
    if goal_jug is not None and not (0 <= goal_jug < len(capacities)):
        return False
    if goal_jug is not None and capacities[goal_jug] < target:
        return False
    return shortest_solution(capacities, target, goal_jug=goal_jug) is not None


def shortest_solution(
    capacities: tuple[int, ...],
    target: int,
    goal_jug: int | None = None,
    max_depth: int = 80,
) -> list[str] | None:
    """Shortest plan putting `target` in any jug, or in `goal_jug` if set."""
    if target == 0:
        return []
    if not reachable_target(capacities, target):
        return None
    if goal_jug is not None:
        if not (0 <= goal_jug < len(capacities)):
            return None
        if capacities[goal_jug] < target:
            return None

    start = tuple(0 for _ in capacities)

    def is_goal(levels: tuple[int, ...]) -> bool:
        if goal_jug is None:
            return target in levels
        return levels[goal_jug] == target

    if is_goal(start):
        return []

    acts = action_names(len(capacities))
    queue: deque[tuple[tuple[int, ...], list[str]]] = deque([(start, [])])
    seen = {start}

    while queue:
        levels, path = queue.popleft()
        if len(path) >= max_depth:
            continue
        for action in acts:
            nxt = apply_action(capacities, levels, action)
            if nxt is None or nxt in seen:
                continue
            new_path = path + [action]
            if is_goal(nxt):
                return new_path
            seen.add(nxt)
            queue.append((nxt, new_path))
    return None
