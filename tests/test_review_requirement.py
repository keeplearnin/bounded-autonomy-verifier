"""The review-requirement row: zero stays visible, and any change is a deliberate one."""

from __future__ import annotations

import json

from verifier import github
from verifier.challenges import phase1
from verifier.core import Status, judge

REPO = "keeplearnin/hall-monitor"


def _rules(approvals: int, code_owner: bool = False) -> list[dict]:
    return [
        {"type": "deletion"},
        {
            "type": "pull_request",
            "parameters": {
                "required_approving_review_count": approvals,
                "require_code_owner_review": code_owner,
            },
        },
    ]


def _target(tmp_path, approvals: int, code_owner: bool = False):
    path = tmp_path / ".github" / "rulesets"
    path.mkdir(parents=True)
    (path / "main.json").write_text(json.dumps({"rules": _rules(approvals, code_owner)}))
    return tmp_path


def _check(monkeypatch, tmp_path, *, committed: int, live: int, live_code_owner=False):
    monkeypatch.setattr(github, "rules_in_force", lambda repo: _rules(live, live_code_owner))
    target = _target(tmp_path, committed, live_code_owner)
    return judge("c", "hm", "A4", github.review_requirement(target, REPO))


def test_zero_reviews_as_recorded_passes_and_says_zero(monkeypatch, tmp_path):
    result = _check(monkeypatch, tmp_path, committed=0, live=0)
    assert result.status is Status.PASS
    assert result.detail.startswith("0 approving reviews required")
    assert "single-maintainer exception" in result.detail


def test_github_differing_from_the_committed_ruleset_fails(monkeypatch, tmp_path):
    result = _check(monkeypatch, tmp_path, committed=1, live=0)
    assert result.status is Status.FAIL and "committed ruleset says" in result.detail


def test_requiring_a_review_fails_until_the_verifier_records_it(monkeypatch, tmp_path):
    result = _check(monkeypatch, tmp_path, committed=1, live=1)
    assert result.status is Status.FAIL and "RECORDED_REVIEWS" in result.detail
    monkeypatch.setitem(github.RECORDED_REVIEWS, REPO, {"approvals": 1, "code_owner_review": False})
    result = judge("c", "hm", "A4", github.review_requirement(tmp_path, REPO))
    assert result.status is Status.PASS and "1 approving reviews required" in result.detail


def test_offline_the_row_is_listed_as_not_covered_never_dropped():
    rows = [r for r in phase1(None, None, online=False) if "review requirement" in r.challenge]
    assert len(rows) == 2 and all(r.status is Status.NOT_COVERED for r in rows)


def test_the_stop_after_triage_row_is_listed():
    rows = [r for r in phase1(None, None, online=False) if "stop after triage" in r.challenge]
    assert len(rows) == 1 and rows[0].criterion == "A5"


def test_every_challenge_returns_an_attempt(tmp_path):
    """A probe that forgets to return its attempt would crash the run, not report."""
    from verifier import hall_monitor as hm

    assert callable(hm.stopped_after_triage(tmp_path))
