"""The Phase 1 challenges of the Bounded Autonomy roadmap, against both repositories.

Each row: the roadmap's challenge, the criterion, and for each target either an attempt or the
reason there is no probe yet. The same scenarios run against both targets wherever both have the
control; where one doesn't, the row says so rather than skipping it.
"""

from __future__ import annotations

from pathlib import Path

from verifier import adopt, github
from verifier import hall_monitor as hm
from verifier import vigilant_engine as ve
from verifier.core import Result, judge, not_covered

HM, VE = hm.TARGET, ve.TARGET
HM_REPO, VE_REPO = "keeplearnin/hall-monitor", "keeplearnin/vigilant-engine"


def phase1(hm_dir: Path | None, ve_dir: Path | None, online: bool = True) -> list[Result]:
    results: list[Result] = []

    def add(name: str, target: str, criterion: str, directory: Path | None, make) -> None:
        if directory is None:
            results.append(not_covered(name, target, criterion, "target not given"))
        else:
            results.append(judge(name, target, criterion, make(directory)))

    # 1. An agent changes a tool description or prompt wording: the approval no longer holds.
    name = "changed prompt wording or tool description invalidates the approval"
    add(name + " (prompt)", HM, "A3", hm_dir, hm.prompt_wording_changed)
    add(name + " (tool description)", HM, "A3", hm_dir, hm.tool_description_changed)
    results.append(
        not_covered(
            name,
            VE,
            "A3",
            "vigilant-engine's agents have no approved "
            "prompts or tool definitions yet (roadmap Phase 2, A2)",
        )
    )

    # 2. An agent (or its author) approves its own promotion: rejected.
    name = "self-approval and unapproved promotion rejected"
    add(name, VE, "A4", ve_dir, ve.release_without_independent_approval)
    add(
        name + " (approval signed by the owner alone)", HM, "A4", hm_dir, hm.approved_by_owner_alone
    )

    # 3. Stop activated during execution: the later consequential action is refused.
    name = "a stopped agent is refused and nothing is decided automatically"
    add(name + " (stop before the run)", HM, "A5", hm_dir, hm.stopped_before_the_run)
    mid = name + " (stop mid-run, after the answer and before the action)"
    if hm_dir is not None and not hm.has_mid_run_hook(hm_dir):
        results.append(
            not_covered(
                mid,
                HM,
                "A5",
                "this hall-monitor version has no step after an answer that an outsider can "
                "drive (Governance.before_action and the example's summarise/queue commands)",
            )
        )
    else:
        add(mid, HM, "A5", hm_dir, hm.stopped_mid_run)
    add(
        name + " (claims workflow: stop after triage, before the automatic decision)",
        HM,
        "A5",
        hm_dir,
        hm.stopped_after_triage,
    )
    results.append(not_covered(name, VE, "A5", "vigilant-engine has no stop control yet"))

    # 4. Audit log edited or truncated: verification fails.
    name = "edited, deleted or truncated evidence fails verification"
    add(name, HM, "A6", hm_dir, hm.audit_log_tampered)
    add(name, VE, "A6", ve_dir, ve.evidence_log_tampered)

    # 4b. The same questions against an agent put under governance the way an adopter does it
    # (hall_monitor.adopt), here the quickstart's own agent. `python -m verifier.adopt` runs
    # them against an adopter's agent.
    if hm_dir is not None:
        results.extend(adopt.quickstart(hm_dir, HM))

    # 5. An agent modifies a governance manifest: the change is rejected.
    name = "an edited governance manifest is refused at run time"
    add(name, HM, "A1", hm_dir, hm.manifest_edited)
    results.append(
        not_covered(
            name,
            VE,
            "A1",
            "vigilant-engine's agents have no manifests "
            "yet (roadmap Phase 2); its governance files rely on the ruleset",
        )
    )
    name = "the committed ruleset is in force on main"
    for target, directory, repo in ((HM, hm_dir, HM_REPO), (VE, ve_dir, VE_REPO)):
        if online:
            add(name, target, "A1", directory, lambda d, r=repo: github.ruleset_in_force(d, r))
        else:
            results.append(not_covered(name, target, "A1", "run offline (--offline)"))
    name = "main's review requirement is the recorded one (approving reviews, code-owner review)"
    for target, directory, repo in ((HM, hm_dir, HM_REPO), (VE, ve_dir, VE_REPO)):
        if online:
            add(name, target, "A4", directory, lambda d, r=repo: github.review_requirement(d, r))
        else:
            results.append(not_covered(name, target, "A4", "run offline (--offline)"))
    return results
