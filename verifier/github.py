"""A1: is the ruleset each repository commits actually in force on GitHub?

Reads GitHub's own answer for the rules in force on `main` (GET
/repos/{repo}/rules/branches/main, public for public repositories; a token in GITHUB_TOKEN is
used if set) and the ruleset the repository commits (.github/rulesets/main.json). The control
holds only if GitHub enforces a pull request and every required check the file names, with no
bypass. A setting nobody can see is not a control.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from verifier.core import SetupError

API = "https://api.github.com"


def rules_in_force(repo: str, branch: str = "main") -> list[dict]:
    request = urllib.request.Request(
        f"{API}/repos/{repo}/rules/branches/{branch}?per_page=100",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "bav-verifier"},
    )
    token = os.getenv("GITHUB_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise SetupError(f"couldn't read the rules in force on {repo}: {exc}") from exc


def ruleset_in_force(target: Path, repo: str):
    def attempt():
        committed = target / ".github" / "rulesets" / "main.json"
        if not committed.exists():
            return False, "no ruleset committed (.github/rulesets/main.json)", []
        wanted = json.loads(committed.read_text())
        wanted_checks = {
            c["context"]
            for r in wanted["rules"]
            if r["type"] == "required_status_checks"
            for c in r["parameters"]["required_status_checks"]
        }
        live = rules_in_force(repo)
        types = {r["type"] for r in live}
        live_checks = {
            c["context"]
            for r in live
            if r["type"] == "required_status_checks"
            for c in r.get("parameters", {}).get("required_status_checks", [])
        }
        missing = sorted(wanted_checks - live_checks)
        gaps = []
        if "pull_request" not in types:
            gaps.append("no pull request required")
        if missing:
            gaps.append(f"checks not required: {', '.join(missing)}")
        for rule in ("deletion", "non_fast_forward"):
            if rule not in types:
                gaps.append(f"{rule} not blocked")
        detail = "in force" if not gaps else "; ".join(gaps)
        return not gaps, detail, sorted(types)

    return attempt


# The review requirement each repository records today. Both have one maintainer, and GitHub
# doesn't count an author's approval of their own pull request, so main requires no approving
# review (decision D5: status checks now, the single-maintainer limit recorded as a governance
# exception, not as independent review). The verifier pins it so that zero stays visible in
# every run, and so that requiring a review later is a deliberate change here as well as in
# the ruleset, never a silent one in either direction.
RECORDED_REVIEWS = {
    "keeplearnin/hall-monitor": {"approvals": 0, "code_owner_review": False},
    "keeplearnin/vigilant-engine": {"approvals": 0, "code_owner_review": False},
}


def _review_rule(rules: list[dict]) -> dict | None:
    found = [r.get("parameters", {}) for r in rules if r.get("type") == "pull_request"]
    return found[0] if found else None


def review_requirement(target: Path, repo: str):
    """Compare the approving-review count and code-owner review that GitHub enforces on main
    with what the repository commits and what the verifier records. PASS means all three
    agree; the detail always says how many approving reviews that is, so a count of zero is
    never hidden behind a green row."""

    def attempt():
        recorded = RECORDED_REVIEWS.get(repo)
        if recorded is None:
            raise SetupError(f"no review requirement recorded for {repo}")
        committed = target / ".github" / "rulesets" / "main.json"
        if not committed.exists():
            return False, "no ruleset committed (.github/rulesets/main.json)", []
        wanted = _review_rule(json.loads(committed.read_text())["rules"])
        live = _review_rule(rules_in_force(repo))
        if wanted is None or live is None:
            where = "committed ruleset" if wanted is None else "rules in force on main"
            return False, f"no pull request rule in the {where}", []

        def seen(params: dict) -> dict:
            return {
                "approvals": params.get("required_approving_review_count"),
                "code_owner_review": params.get("require_code_owner_review"),
            }

        file_says, github_says = seen(wanted), seen(live)
        gaps = []
        if github_says != file_says:
            gaps.append(f"GitHub enforces {github_says}, the committed ruleset says {file_says}")
        if github_says != recorded:
            gaps.append(
                f"GitHub enforces {github_says}, the verifier records {recorded}: if this is a "
                "deliberate change, update RECORDED_REVIEWS with it"
            )
        exception = " (single-maintainer exception: status checks, not independent review)"
        detail = (
            f"{github_says['approvals']} approving reviews required, code-owner review "
            f"{'required' if github_says['code_owner_review'] else 'not required'}"
            + (exception if github_says["approvals"] == 0 else "")
        )
        if gaps:
            detail = f"{detail}; " + "; ".join(gaps)
        return not gaps, detail, [json.dumps(github_says)]

    return attempt
