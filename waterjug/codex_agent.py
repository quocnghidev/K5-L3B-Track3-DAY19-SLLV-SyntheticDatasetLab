"""LLM / local agents that propose a water-jug action plan.

Primary path: Claude Code CLI (`claude -p`). Codex CLI remains available as fallback.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA = ROOT / "schemas" / "actions.schema.json"
SYSTEM_PROMPT = (
    "You solve water-jug puzzles. Reply with JSON matching the provided schema only. "
    "Do not call tools. Prefer a short correct action plan."
)


@dataclass
class AgentResult:
    actions: list[str]
    raw_text: str
    returncode: int
    stderr: str
    parse_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "actions": list(self.actions),
            "raw_text": self.raw_text,
            "returncode": self.returncode,
            "stderr": self.stderr,
            "parse_error": self.parse_error,
        }


def _extract_json_object(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if not text:
        return None
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence:
        try:
            obj = json.loads(fence.group(1))
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass

    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            obj = json.loads(text[start : end + 1])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            return None
    return None


def parse_actions(text: str) -> tuple[list[str], str | None]:
    obj = _extract_json_object(text)
    if obj is None:
        return [], "could not parse JSON object from model output"
    actions = obj.get("actions")
    if not isinstance(actions, list):
        return [], "JSON missing list field 'actions'"
    out: list[str] = []
    for item in actions:
        if not isinstance(item, str):
            return [], f"non-string action: {item!r}"
        out.append(item)
    return out, None


class ClaudeAgent:
    """Thin wrapper around Claude Code CLI (`claude -p`) for one-shot plans."""

    def __init__(
        self,
        claude_bin: str | None = None,
        schema_path: Path | None = None,
        model: str | None = None,
        effort: str | None = None,
        timeout_sec: int = 120,
    ) -> None:
        self.claude_bin = claude_bin or os.environ.get("CLAUDE_BIN", "claude")
        self.schema_path = Path(schema_path) if schema_path else DEFAULT_SCHEMA
        # Alias `sonnet` resolves to Claude Sonnet 5.5 on current Claude Code builds.
        self.model = model or os.environ.get("CLAUDE_MODEL", "sonnet")
        self.effort = (effort or os.environ.get("CLAUDE_EFFORT", "low")).lower()
        self.timeout_sec = timeout_sec

    def propose(self, prompt: str) -> AgentResult:
        if not self.schema_path.is_file():
            return AgentResult(
                actions=[],
                raw_text="",
                returncode=127,
                stderr=f"missing schema: {self.schema_path}",
                parse_error="schema file missing",
            )

        try:
            schema_obj = json.loads(self.schema_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            return AgentResult(
                actions=[],
                raw_text="",
                returncode=127,
                stderr=str(exc),
                parse_error="invalid schema JSON",
            )
        # Claude CLI rejects $schema/$id meta refs on some builds.
        if isinstance(schema_obj, dict):
            schema_obj.pop("$schema", None)
            schema_obj.pop("$id", None)
        schema_text = json.dumps(schema_obj, ensure_ascii=False)
        cmd = [
            self.claude_bin,
            "-p",
            "--tools",
            "",
            "--output-format",
            "json",
            "--json-schema",
            schema_text,
            "--system-prompt",
            SYSTEM_PROMPT,
            "--model",
            self.model,
            "--effort",
            self.effort,
            prompt,
        ]

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self.timeout_sec,
                cwd=str(ROOT),
            )
        except FileNotFoundError:
            return AgentResult(
                actions=[],
                raw_text="",
                returncode=127,
                stderr=f"claude binary not found: {self.claude_bin}",
                parse_error="claude not found",
            )
        except subprocess.TimeoutExpired as exc:
            return AgentResult(
                actions=[],
                raw_text=(exc.stdout or "") if isinstance(exc.stdout, str) else "",
                returncode=124,
                stderr=f"timeout after {self.timeout_sec}s",
                parse_error="timeout",
            )

        raw_out = proc.stdout or ""
        stderr = proc.stderr or ""
        actions: list[str] = []
        err: str | None = None
        display_raw = raw_out

        try:
            envelope = json.loads(raw_out) if raw_out.strip() else None
        except json.JSONDecodeError:
            envelope = None

        if isinstance(envelope, dict):
            if envelope.get("is_error"):
                err = (
                    envelope.get("api_error")
                    or envelope.get("result")
                    or "claude reported is_error"
                )
            structured = envelope.get("structured_output")
            if isinstance(structured, dict):
                actions, err2 = parse_actions(json.dumps(structured))
                err = err or err2
                display_raw = json.dumps(structured, ensure_ascii=False)
            elif not actions:
                result_text = envelope.get("result")
                if isinstance(result_text, str) and result_text.strip():
                    actions, err2 = parse_actions(result_text)
                    err = err or err2
                    display_raw = result_text
                elif err is None:
                    err = "claude JSON envelope missing structured_output/result"
        else:
            actions, err = parse_actions(raw_out)
            if err and proc.returncode != 0 and not raw_out.strip():
                err = f"claude failed rc={proc.returncode} with empty output"

        return AgentResult(
            actions=actions,
            raw_text=display_raw,
            returncode=proc.returncode,
            stderr=stderr,
            parse_error=err,
        )


class CodexAgent:
    """Thin wrapper around `codex exec` for one-shot structured plans."""

    def __init__(
        self,
        codex_bin: str | None = None,
        schema_path: Path | None = None,
        model: str | None = None,
        timeout_sec: int = 180,
        sandbox: str = "read-only",
    ) -> None:
        self.codex_bin = codex_bin or os.environ.get("CODEX_BIN", "codex")
        self.schema_path = Path(schema_path) if schema_path else DEFAULT_SCHEMA
        self.model = model or os.environ.get("CODEX_MODEL")
        self.timeout_sec = timeout_sec
        self.sandbox = sandbox

    def propose(self, prompt: str) -> AgentResult:
        if not self.schema_path.is_file():
            return AgentResult(
                actions=[],
                raw_text="",
                returncode=127,
                stderr=f"missing schema: {self.schema_path}",
                parse_error="schema file missing",
            )

        with tempfile.TemporaryDirectory(prefix="lab19_codex_") as tmp:
            out_path = Path(tmp) / "last_message.txt"
            cmd = [
                self.codex_bin,
                "exec",
                "--ephemeral",
                "--skip-git-repo-check",
                "--color",
                "never",
                "-s",
                self.sandbox,
                "--output-schema",
                str(self.schema_path),
                "-o",
                str(out_path),
            ]
            if self.model:
                cmd.extend(["-c", f'model="{self.model}"'])
            cmd.append(prompt)

            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout_sec,
                    cwd=str(ROOT),
                )
            except FileNotFoundError:
                return AgentResult(
                    actions=[],
                    raw_text="",
                    returncode=127,
                    stderr=f"codex binary not found: {self.codex_bin}",
                    parse_error="codex not found",
                )
            except subprocess.TimeoutExpired as exc:
                return AgentResult(
                    actions=[],
                    raw_text=(exc.stdout or "") if isinstance(exc.stdout, str) else "",
                    returncode=124,
                    stderr=f"timeout after {self.timeout_sec}s",
                    parse_error="timeout",
                )

            raw = ""
            if out_path.is_file():
                raw = out_path.read_text(encoding="utf-8", errors="replace")
            if not raw.strip():
                # Fallback: some builds only print to stdout.
                raw = proc.stdout or ""

            actions, err = parse_actions(raw)
            stderr = proc.stderr or ""
            if err and "upstream_error" in stderr:
                err = "codex upstream_error (empty/unusable model output)"
            elif err and proc.returncode != 0 and not raw.strip():
                err = f"codex failed rc={proc.returncode} with empty output"
            return AgentResult(
                actions=actions,
                raw_text=raw,
                returncode=proc.returncode,
                stderr=stderr,
                parse_error=err,
            )


class ReferenceAgent:
    """Deterministic stand-in that uses the BFS solver (for smoke tests)."""

    def __init__(self, env_factory) -> None:
        self.env_factory = env_factory

    def propose_for_seed(self, seed: int) -> AgentResult:
        env = self.env_factory()
        env.reset(seed)
        sol = env.reference_solution() or []
        return AgentResult(
            actions=sol,
            raw_text=json.dumps({"actions": sol}),
            returncode=0,
            stderr="",
            parse_error=None,
        )


class HeuristicAgent:
    """Local non-LLM agent with mid pass-rate (fallback when Codex is unavailable).

    Mixes correct BFS plans, truncated plans, random legal walks, and empty output
    so the verifier sees both PASS and FAIL without inventing numbers.
    """

    def __init__(self, env_factory, attempt_salt: int = 0) -> None:
        self.env_factory = env_factory
        self.attempt_salt = attempt_salt

    def propose_for_seed(self, seed: int, attempt: int = 1) -> AgentResult:
        import random

        from waterjug.solver import action_names

        env = self.env_factory()
        env.reset(seed)
        assert env.state is not None
        rng = random.Random((seed * 1009) ^ (attempt * 9176) ^ self.attempt_salt)
        sol = env.reference_solution() or []
        legal = action_names(len(env.state.capacities))
        mode = rng.random()

        if mode < 0.35 and sol:
            actions = list(sol)
            note = "full_bfs"
        elif mode < 0.60 and sol:
            cut = max(1, len(sol) // 2)
            actions = list(sol[:cut])
            note = "truncated_bfs"
        elif mode < 0.85:
            length = rng.randint(1, 8)
            actions = [rng.choice(legal) for _ in range(length)]
            note = "random_legal"
        else:
            actions = []
            note = "empty"

        payload = {"actions": actions, "rationale": f"heuristic:{note}"}
        return AgentResult(
            actions=actions,
            raw_text=json.dumps(payload),
            returncode=0,
            stderr="",
            parse_error=None,
        )
