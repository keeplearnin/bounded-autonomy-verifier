"""The control report says only what the run showed."""

from __future__ import annotations

import json

from verifier import report
from verifier.standard import CRITERIA


def _r(criterion, target, status, challenge="c", detail="d", evidence=()):
    return {
        "challenge": challenge,
        "target": target,
        "criterion": criterion,
        "status": status,
        "detail": detail,
        "evidence": list(evidence),
    }


def _run(*results):
    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {
        "at": "2026-12-14T00:00:00+00:00",
        "targets": {"hall-monitor": "a" * 40, "vigilant-engine": "b" * 40},
        "counts": counts,
        "results": list(results),
    }


def test_every_criterion_a1_to_a11_is_in_the_report():
    md = report.markdown(_run())
    assert [c.id for c in CRITERIA] == [f"A{i}" for i in range(1, 12)]
    for c in CRITERIA:
        assert f"### {c.id}: {c.property}" in md


def test_standings_follow_the_results_and_never_round_up():
    s = report.standing
    assert s([]).status == report.NOT_COVERED
    assert s([_r("A5", "t", "NOT_COVERED")]).status == report.NOT_COVERED
    assert s([_r("A5", "t", "PASS")]).status == report.VERIFIED
    assert s([_r("A5", "t", "PASS"), _r("A5", "t", "NOT_COVERED")]).status == report.PARTLY
    assert s([_r("A5", "t", "PASS"), _r("A5", "t", "ERROR")]).status == report.NOT_SHOWN
    assert s([_r("A5", "t", "ERROR"), _r("A5", "t", "FAIL")]).status == report.FAILING


def test_a_deliberately_broken_control_is_reported_as_failing():
    run = _run(
        _r("A5", "hall-monitor", "FAIL", "stop mid-run", "queue exit 0", ["ticket-mid: queued"])
    )
    md = report.markdown(run)
    assert "| A5 | Stop enforcement | Failing |" in md
    assert "Failing: A5 (hall-monitor)" in md and "ticket-mid: queued" in md
    assert report.assess(run)["A11"]["hall-monitor"].status == report.FAILING


def test_gaps_name_the_reason_and_what_the_roadmap_plans():
    run = _run(_r("A5", "vigilant-engine", "NOT_COVERED", "stop", "no stop control yet"))
    md = report.markdown(run)
    assert "vigilant-engine: stop: no stop control yet" in md
    assert "Planned, not run by this verifier yet" in md  # A2, A6, A7...
    assert "No challenge exists for this criterion." in md  # A4 here: nothing ran


def test_a11_is_verified_only_when_every_other_criterion_is():
    others = [c.id for c in CRITERIA if c.id != "A11"]
    run = _run(*[_r(c, t, "PASS") for c in others for t in report.TARGETS])
    assert report.assess(run)["A11"]["hall-monitor"].status == report.VERIFIED
    run["results"].append(_r("A9", "hall-monitor", "NOT_COVERED"))
    assert report.assess(run)["A11"]["hall-monitor"].status == report.PARTLY


def test_nothing_is_called_operationally_demonstrated_or_implemented():
    md = report.markdown(_run(_r("A1", "hall-monitor", "PASS")))
    table = md.split("## Criteria")[0]
    assert "Operationally demonstrated" not in table and "Implemented" not in table
    assert "nothing here is Operationally demonstrated" in md


def test_the_html_escapes_what_the_targets_reported():
    run = _run(_r("A6", "hall-monitor", "PASS", "<script>x</script>", "a & b", ["<b>"]))
    page = report.render_html(run)
    assert "<script>x" not in page and "&lt;script&gt;x" in page and "a &amp; b" in page
    assert page.startswith("<!DOCTYPE html>")


def test_the_command_writes_both_reports_and_refuses_a_file_that_isnt_results(tmp_path):
    results = tmp_path / "phase1.json"
    results.write_text(json.dumps(_run(_r("A1", "hall-monitor", "PASS"))))
    md, page = tmp_path / "out" / "report.md", tmp_path / "out" / "report.html"
    assert report.main([str(results), "--md", str(md), "--html", str(page)]) == 0
    assert "# Bounded Autonomy control report" in md.read_text()
    assert "<h1>Bounded Autonomy control report</h1>" in page.read_text()
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    assert report.main([str(bad)]) == 2
