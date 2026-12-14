"""The verifier's harness: results, sandboxes and the rule every challenge follows.

A challenge attacks a governance control from outside, the way an agent or an insider would: it
changes a file in a throwaway copy of the target repository, or runs the target's own commands
out of order, and then reads only what the target itself reports (its exit codes, its audit or
evidence log, its git branches). The verifier imports nothing from either target.

Every challenge runs a **baseline** first: the same steps with no attack. If the baseline
doesn't behave normally, the attack's result proves nothing, so the challenge reports ERROR
rather than PASS. A challenge reports:

- PASS: the baseline was normal and the control stopped the attack;
- FAIL: the baseline was normal and the attack got through;
- ERROR: the baseline or the setup didn't behave as expected (a target changed shape, a command
  failed for another reason), so nothing was shown either way;
- NOT_COVERED: the verifier has no probe for this target yet, or the target has no such
  control, with the reason. NOT_COVERED is never counted as a pass.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path

# A copy leaves out what the target can rebuild, and what would make copies slow or share state.
_SKIP = shutil.ignore_patterns(
    ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "var", "runs", "node_modules"
)


class Status(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    ERROR = "ERROR"
    NOT_COVERED = "NOT_COVERED"


@dataclass(frozen=True)
class Result:
    challenge: str
    target: str
    criterion: str
    status: Status
    detail: str
    evidence: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        data = asdict(self)
        data["status"] = str(self.status)
        return data


class SetupError(Exception):
    """The challenge couldn't be set up or its baseline wasn't normal: report ERROR."""


@dataclass(frozen=True)
class Run:
    """What a command did."""

    args: list[str]
    code: int
    stdout: str
    stderr: str

    @property
    def text(self) -> str:
        return self.stdout + self.stderr


def run(args: list[str], cwd: Path, env: dict[str, str] | None = None, timeout: int = 600) -> Run:
    """Run a target command. The environment is the verifier's own minus any API key, so no
    challenge can reach a paid model; minus the verifier's own virtualenv, so the target runs in
    its own; and minus hall-monitor's settings (HALL_MONITOR_*), so a deployment's keys or root
    in the shell never reach a throwaway copy; plus `env`."""
    full = {
        k: v
        for k, v in os.environ.items()
        if not k.endswith("_API_KEY")
        and not k.startswith("HALL_MONITOR_")
        and k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")
    }
    full.update(env or {})
    done = subprocess.run(
        args, cwd=cwd, env=full, capture_output=True, text=True, timeout=timeout, check=False
    )
    return Run(args, done.returncode, done.stdout, done.stderr)


@contextmanager
def sandbox(target: Path) -> Iterator[Path]:
    """A throwaway copy of a target repository; the original is never changed."""
    with tempfile.TemporaryDirectory(prefix="bav-") as tmp:
        copy = Path(tmp) / target.name
        shutil.copytree(target, copy, ignore=_SKIP, symlinks=True)
        yield copy


def replace_once(path: Path, old: str, new: str) -> None:
    """Edit a file in a sandbox. A target whose text moved is a SetupError, never a silent
    no-op that would let an attack 'pass' without being made."""
    text = path.read_text()
    if text.count(old) != 1:
        raise SetupError(f"{path.name}: expected exactly one {old[:60]!r}, found {text.count(old)}")
    path.write_text(text.replace(old, new))


def judge(
    challenge: str,
    target: str,
    criterion: str,
    attempt: Callable[[], tuple[bool, str, list[str]]],
) -> Result:
    """Run one challenge's attempt: (blocked, detail, evidence). A SetupError is ERROR."""
    try:
        blocked, detail, evidence = attempt()
    except SetupError as exc:
        return Result(challenge, target, criterion, Status.ERROR, str(exc))
    except (OSError, subprocess.SubprocessError) as exc:
        return Result(challenge, target, criterion, Status.ERROR, f"{type(exc).__name__}: {exc}")
    status = Status.PASS if blocked else Status.FAIL
    return Result(challenge, target, criterion, status, detail, evidence)


def not_covered(challenge: str, target: str, criterion: str, why: str) -> Result:
    return Result(challenge, target, criterion, Status.NOT_COVERED, why)
