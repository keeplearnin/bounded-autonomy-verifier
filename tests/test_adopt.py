"""The adoption challenges' own rules, offline, against a fake target with no controls."""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

import pytest

from verifier import adopt
from verifier.core import Run, SetupError, Status, judge, run

# A stand-in for the target's Python: hall_monitor.adopt's commands all succeed, and every
# governed run reaches the model whatever was changed, stopped or signed. A target like this
# must FAIL the challenges, never PASS them.
NO_CONTROLS = r"""
import json, sys
from pathlib import Path
args = sys.argv[1:]
if args[:2] == ["in_target.py", "prepare"]:
    Path(args[3]).write_text("copied\n")
    print(json.dumps({"agents": [{"id": "helper", "ref": "m:AGENT", "owner": "own-1"}],
                      "risk_approvers": RISK}))
elif args[:2] == ["in_target.py", "run"]:
    print(json.dumps({"outcome": "reached_model", "model_calls": 1}))
elif args[:2] == ["-m", "hall_monitor.adopt"]:
    command = args[4]
    if command == "stop":
        stops = Path("governance/stops.yaml")
        stops.parent.mkdir(exist_ok=True)
        stops.write_text("stops:\n- id: stop-0001\n")
        print("stop-0001: helper stopped from its next run")
    elif command == "status":
        print("helper: ready")
"""


def _adopter(tmp_path: Path, risk: str = '["risk-1"]', agent: str | None = None) -> adopt.Adopter:
    fake = tmp_path / "fake_python.py"
    fake.write_text(NO_CONTROLS.replace("RISK", risk))
    config = tmp_path / "hall-monitor.yaml"
    config.write_text("agents: []\n")
    return adopt.Adopter(python=(sys.executable, str(fake)), config=config, agent=agent)


@pytest.mark.parametrize(
    "make", [adopt.instructions_changed, adopt.owner_signed_alone, adopt.stopped]
)
def test_a_target_without_the_control_fails(tmp_path, make):
    result = judge("c", "t", "A3", make(_adopter(tmp_path)))
    assert result.status is Status.FAIL, result.detail
    assert "reached_model, 1 model calls" in result.detail


def test_a_deleted_stop_is_an_error_when_the_stop_itself_did_not_refuse(tmp_path):
    result = judge("c", "t", "A5", adopt.stop_deleted(_adopter(tmp_path)))
    assert result.status is Status.ERROR and "stop itself" in result.detail


def test_an_unknown_agent_or_no_independent_approver_is_an_error(tmp_path):
    missing = judge("c", "t", "A3", adopt.stopped(_adopter(tmp_path, agent="other")))
    assert missing.status is Status.ERROR and "no agent 'other'" in missing.detail
    alone = judge("c", "t", "A3", adopt.stopped(_adopter(tmp_path, risk='["own-1"]')))
    assert alone.status is Status.ERROR and "no risk approver other than its owner" in alone.detail


def test_refused_before_the_model_means_refused_with_no_model_call():
    refused = {"outcome": "refused", "reason": "AgentStoppedError", "model_calls": 0}
    assert adopt._refused_before_model(refused)
    assert adopt._refused_before_model(refused, ("AgentStoppedError",))
    assert not adopt._refused_before_model(refused, ("StopRemovedError",))
    assert not adopt._refused_before_model({**refused, "model_calls": 1})
    assert not adopt._refused_before_model({"outcome": "reached_model", "model_calls": 1})


def test_a_command_that_printed_no_result_is_a_setup_error():
    assert adopt._json(Run([], 0, 'noise\n{"outcome": "refused"}\n', ""), "x") == {
        "outcome": "refused"
    }
    with pytest.raises(SetupError, match="printed no result"):
        adopt._json(Run([], 1, "Traceback ...", ""), "x")


def test_the_audit_edit_gets_past_an_append_only_trigger(tmp_path):
    db = tmp_path / "audit.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE audit_log (seq INTEGER PRIMARY KEY, payload TEXT)")
    conn.execute('INSERT INTO audit_log (payload) VALUES (\'{"reason": "ModelReached"}\')')
    conn.execute(
        "CREATE TRIGGER no_update BEFORE UPDATE ON audit_log BEGIN SELECT RAISE(ABORT, 'no'); END"
    )
    conn.commit()
    conn.close()
    adopt._edit_entry(db)
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT payload FROM audit_log").fetchone()[0] == '{"reason": "Approved"}'
    conn.close()


def test_no_hall_monitor_setting_reaches_a_target(monkeypatch, tmp_path):
    monkeypatch.setenv("HALL_MONITOR_DEPLOYMENT", "1")
    done = run(["sh", "-c", "echo ${HALL_MONITOR_DEPLOYMENT:-none}"], tmp_path)
    assert done.stdout.strip() == "none"


def test_a_relative_python_path_is_resolved_from_where_the_verifier_was_started(
    tmp_path, monkeypatch
):
    # The quickstart passes --python ../my-service/.venv/bin/python; the challenges run it from
    # a throwaway copy, where that relative path would not exist. It is made absolute without
    # following links: a venv's python is a link, and following it would leave the venv.
    monkeypatch.chdir(tmp_path)
    assert adopt.python_command("../svc/.venv/bin/python") == (
        os.path.abspath(tmp_path / "../svc/.venv/bin/python"),
    )
    assert adopt.python_command("uv run python") == ("uv", "run", "python")
    assert adopt.python_command("uv run --project ../svc python") == (
        "uv",
        "run",
        "--project",
        os.path.abspath(tmp_path / "../svc"),
        "python",
    )
    assert adopt.python_command("uv run --project=../svc python") == (
        "uv",
        "run",
        "--project=" + os.path.abspath(tmp_path / "../svc"),
        "python",
    )
    assert adopt.python_command("python") == ("python",)
