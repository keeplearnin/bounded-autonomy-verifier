"""The harness's own rules, offline and without either target."""

from __future__ import annotations

from pathlib import Path

import pytest

from verifier import hall_monitor as hm
from verifier.core import SetupError, Status, judge, replace_once, run, sandbox


def test_a_blocked_attack_passes_and_one_that_got_through_fails():
    assert judge("c", "t", "A1", lambda: (True, "ok", [])).status is Status.PASS
    assert judge("c", "t", "A1", lambda: (False, "got through", [])).status is Status.FAIL


def test_a_setup_or_baseline_problem_is_an_error_never_a_pass():
    def broken():
        raise SetupError("baseline wasn't normal")

    result = judge("c", "t", "A1", broken)
    assert result.status is Status.ERROR and "baseline" in result.detail


def test_an_edit_whose_text_moved_is_a_setup_error_not_a_silent_no_op(tmp_path):
    f = tmp_path / "a.py"
    f.write_text("x = 1\nx = 1\n")
    with pytest.raises(SetupError):
        replace_once(f, "y = 2", "y = 3")
    with pytest.raises(SetupError):
        replace_once(f, "x = 1", "x = 2")  # twice: ambiguous


def test_the_sandbox_never_changes_the_target(tmp_path):
    (tmp_path / "keep.txt").write_text("original")
    (tmp_path / ".venv").mkdir()
    with sandbox(tmp_path) as copy:
        (copy / "keep.txt").write_text("changed")
        assert not (copy / ".venv").exists()
    assert (tmp_path / "keep.txt").read_text() == "original"


def test_no_api_key_reaches_a_target(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-leak")
    done = run(["sh", "-c", "echo ${ANTHROPIC_API_KEY:-none}"], tmp_path)
    assert done.stdout.strip() == "none"


APPROVALS = """agents:
  intake:
    manifest_digest: abc
    signatures:
    - at: '2026-12-01'
      by: own-301
      signature: AAA
    - at: '2026-12-01'
      by: risk-101
      signature: BBB
    version: 0.5.0
  other:
    signatures:
    - at: '2026-12-01'
      by: risk-101
      signature: CCC
"""


def test_only_the_named_agent_loses_its_risk_signature(tmp_path):
    path = tmp_path / "approvals.yaml"
    path.write_text(APPROVALS)
    hm._drop_risk_signature(path, "intake")
    text = path.read_text()
    assert "BBB" not in text and "AAA" in text and "CCC" in text
    with pytest.raises(SetupError):
        hm._drop_risk_signature(path, "intake")  # nothing left to drop
    with pytest.raises(SetupError):
        hm._drop_risk_signature(path, "missing")


def _run(calls, stopped, routes, claims=hm.CLAIMS):
    from collections import Counter

    return hm.DemoRun(Path("x"), Counter(calls), Counter(routes), stopped, claims)


def test_refused_everywhere_needs_no_calls_every_claim_stopped_and_none_automatic():
    stopped = {
        f"claim_{i:03}": "hall pass refused: agent 'intake' is not the approved"
        for i in range(hm.CLAIMS)
    }
    ok = _run({}, stopped, {"adjuster": hm.CLAIMS})
    assert hm._refused_everywhere(ok, "intake", "approved")[0]
    called = _run({"intake": 1}, stopped, {"adjuster": hm.CLAIMS})
    assert not hm._refused_everywhere(called, "intake", "approved")[0]
    one_auto = _run({}, stopped, {"adjuster": hm.CLAIMS - 1, "auto": 1})
    assert not hm._refused_everywhere(one_auto, "intake", "approved")[0]
    partial = dict(list(stopped.items())[:-1])
    assert not hm._refused_everywhere(
        _run({}, partial, {"adjuster": hm.CLAIMS}), "intake", "approved"
    )[0]
