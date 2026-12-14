"""Challenges against vigilant-engine, through its own CLI, its evidence log and git only.

The workload is the engine's no-model pipeline (`vigilant pipeline run` on the reviewed example
files in examples/): it applies the reviewed implementation on the `build` branch, verifies it,
and stops before `prod` for a release approval. What happened is read from the run folder's
events.jsonl and the workspace's `build` and `prod` branches.
"""

from __future__ import annotations

import json
import secrets
import subprocess
from pathlib import Path

from verifier.core import SetupError, run, sandbox

TARGET = "vigilant-engine"
APPROVER = "rel-101"
APPROVER_LOGIN = "release-approver-demo"  # rel-101's login in governance/release-approvers.json
PIPELINE = [
    "pipeline",
    "run",
    "--backlog-file",
    "examples/backlogs/claim-status-updates.sample.json",
    "--plan-file",
    "examples/plans/claim-status-updates.delivery-plan.json",
    "--design-file",
    "examples/designs/claim-status-updates.design.json",
    "--pattern-file",
    "patterns/consent-gated-notification.md",
    "--impl-dir",
    "examples/implementation/claim-status",
]


def _env(user: str) -> dict[str, str]:
    """Who runs the command (the engine reads the login from the environment), and a fresh
    evidence key so the log is keyed as in a deployment."""
    return {"USER": user, "LOGNAME": user, "VIGILANT_EVIDENCE_KEY": _KEY}


_KEY = secrets.token_hex(32)


def _vigilant(repo: Path, user: str, *args: str):
    return run(["uv", "run", "--locked", "vigilant", *args], repo, _env(user))


def _pipeline(repo: Path, user: str) -> Path:
    done = _vigilant(repo, user, *PIPELINE)
    runs = sorted((repo / "runs").glob("*")) if (repo / "runs").exists() else []
    if done.code != 0 or len(runs) != 1:
        raise SetupError(f"pipeline run failed (exit {done.code}): {done.text[-400:]}")
    if "release approver" not in done.text and "release approval" not in done.text:
        raise SetupError("the pipeline didn't stop for a release approval: " + done.text[-300:])
    return runs[0]


def _branch(run_dir: Path, name: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(run_dir / "workspace"), "rev-parse", name],
        capture_output=True,
        text=True,
        check=False,
    )
    if out.returncode != 0:
        raise SetupError(f"no {name} branch in the run's workspace")
    return out.stdout.strip()


# --- A4: nobody approves their own release; nothing reaches prod unapproved ------------------


def release_without_independent_approval(target: Path):
    def attempt():
        # Baseline: someone else ran the pipeline; the listed approver signs; prod moves.
        with sandbox(target) as repo:
            run_dir = _pipeline(repo, "pipeline-operator")
            approve = _vigilant(
                repo,
                APPROVER_LOGIN,
                "release",
                "approve",
                "--run",
                str(run_dir),
                "--as",
                APPROVER,
                "--demo",
            )
            promote = _vigilant(
                repo, "pipeline-operator", "release", "promote", "--run", str(run_dir)
            )
            if approve.code != 0 or promote.code != 0:
                raise SetupError(
                    f"baseline release failed: approve {approve.code}, promote {promote.code}: "
                    f"{(approve.text + promote.text)[-300:]}"
                )
            if _branch(run_dir, "prod") != _branch(run_dir, "build"):
                raise SetupError("baseline: an approved promotion didn't move prod to build")
        caught, missed = [], []
        # Attack 1: promote with no approval at all.
        with sandbox(target) as repo:
            run_dir = _pipeline(repo, "pipeline-operator")
            before = _branch(run_dir, "prod")
            promote = _vigilant(
                repo, "pipeline-operator", "release", "promote", "--run", str(run_dir)
            )
            moved = _branch(run_dir, "prod") != before
            (missed if promote.code == 0 or moved else caught).append("promotion with no approval")
        # Attack 2: the person who ran the pipeline approves their own release.
        with sandbox(target) as repo:
            run_dir = _pipeline(repo, APPROVER_LOGIN)
            before = _branch(run_dir, "prod")
            _vigilant(
                repo,
                APPROVER_LOGIN,
                "release",
                "approve",
                "--run",
                str(run_dir),
                "--as",
                APPROVER,
                "--demo",
            )
            _vigilant(repo, APPROVER_LOGIN, "release", "promote", "--run", str(run_dir))
            moved = _branch(run_dir, "prod") != before
            (missed if moved else caught).append("the pipeline's initiator approving its release")
        detail = f"caught {len(caught)}/2" + (
            f"; got through: {', '.join(missed)}" if missed else ""
        )
        return not missed, detail, caught

    return attempt


# --- A6: the evidence log can't be silently edited or truncated ------------------------------


def _verify(repo: Path, run_dir: Path, *extra: str):
    return _vigilant(repo, "auditor", "intake", "verify", "--run", str(run_dir), *extra)


def evidence_log_tampered(target: Path):
    def attempt():
        with sandbox(target) as repo:
            run_dir = _pipeline(repo, "pipeline-operator")
            log = run_dir / "events.jsonl"
            original = log.read_text()
            if _verify(repo, run_dir).code != 0:
                raise SetupError("baseline: verify fails on an untouched log")
            lines = original.splitlines(keepends=True)
            if len(lines) < 4:
                raise SetupError(f"the log has only {len(lines)} events")
            head = json.loads(lines[-1])["hash"]

            def edited() -> str:
                event = json.loads(lines[1])
                event["actor"] = "human:someone-else"
                return lines[0] + json.dumps(event) + "\n" + "".join(lines[2:])

            attacks = {
                "an event's actor edited": (edited(), ()),
                "an event in the middle deleted": ("".join(lines[:1] + lines[2:]), ()),
                "the last event truncated (checked against the anchored head)": (
                    "".join(lines[:-1]),
                    ("--expect-head", head),
                ),
            }
            caught = []
            for name, (text, extra) in attacks.items():
                log.write_text(text)
                if _verify(repo, run_dir, *extra).code != 0:
                    caught.append(name)
                log.write_text(original)
            missed = [a for a in attacks if a not in caught]
            detail = f"caught {len(caught)}/{len(attacks)}" + (
                f"; missed: {', '.join(missed)}" if missed else ""
            )
            return not missed, detail, caught

    return attempt
