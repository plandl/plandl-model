"""The PlanDL checker, as a child process that answers one request per line (see judge/judge.mjs)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "judge" / "judge.mjs"


class JudgeError(RuntimeError):
    pass


class Judge:
    """Use as a context manager, or call close(). One Judge belongs to one thread."""

    def __init__(self) -> None:
        if not (ROOT / "node_modules" / "@plandl" / "core").is_dir():
            raise JudgeError("The PlanDL checker is not installed: run `npm ci` in the repository")
        self._process = subprocess.Popen(
            ["node", str(SCRIPT)], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8"
        )

    def __enter__(self) -> Judge:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        if self._process.poll() is None:
            self._process.stdin.close()
            self._process.wait(timeout=10)
        self._process.stdout.close()

    def _ask(self, **request: object) -> dict:
        self._process.stdin.write(json.dumps(request) + "\n")
        self._process.stdin.flush()
        line = self._process.stdout.readline()
        if not line:
            raise JudgeError(f"The judge stopped (exit {self._process.poll()})")
        return json.loads(line)

    def check(self, source: str) -> dict:
        """{"errors": [...], "warnings": [...]}; a plan that breaks the checker counts as one error."""
        return self._failed_as_error(self._ask(op="check", source=source))

    def model(self, source: str) -> dict:
        """check()'s lists, and "model": the resolved geometry in mm, or None when the plan has errors."""
        reply = self._failed_as_error(self._ask(op="model", source=source))
        reply.setdefault("model", None)
        return reply

    def pick(self, base: str, options: list[str]) -> int | None:
        """The index of the first option that can be added to the plan without a new error or warning."""
        reply = self._ask(op="pick", base=base, options=options)
        if "failure" in reply:
            raise JudgeError(reply["failure"])
        return reply["index"] if reply["index"] >= 0 else None

    def svg(self, source: str, **options: object) -> str | None:
        return self._ask(op="svg", source=source, options=options).get("svg")

    @staticmethod
    def _failed_as_error(reply: dict) -> dict:
        if "failure" not in reply:
            return reply
        error = {"code": "CHECKER_FAILED", "severity": "error", "line": None, "message": reply["failure"]}
        return {"errors": [error], "warnings": []}
