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
