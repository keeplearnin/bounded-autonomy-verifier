"""The Bounded Autonomy Standard's eleven criteria, as the roadmap states them, and what this
verifier does and does not yet challenge for each.

The criteria are frozen for the roadmap period. `planned` names the roadmap challenges for a
criterion that this verifier doesn't run yet, so a report can say what is missing rather than
leave a criterion blank.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Criterion:
    id: str
    property: str
    requirement: str
    planned: str = ""


CRITERIA = (
    Criterion(
        "A1",
        "Change control",
        "Governance code cannot reach main without required checks and controlled review.",
    ),
    Criterion(
        "A2",
        "Governed model access",
        "Every model call passes through an approved, observable, budgeted and "
        "policy-controlled path.",
        "A direct SDK model call is blocked or detected (roadmap R3 for vigilant-engine, R4 for "
        "both).",
    ),
    Criterion(
        "A3",
        "Approval integrity",
        "An approval binds to the exact prompt, tool definitions and output schema it authorises.",
    ),
    Criterion(
        "A4",
        "Human authority",
        "Consequential actions need valid human authorisation; no one approves their own work.",
    ),
    Criterion(
        "A5",
        "Stop enforcement",
        "A stop blocks every later model call, tool call and automatic consequential action.",
    ),
    Criterion(
        "A6",
        "Evidence integrity",
        "Audit chains are keyed, anchored independently and verified on a schedule.",
        "A replaced chain head is caught by an independent anchor (roadmap R5).",
    ),
    Criterion(
        "A7",
        "Signing and identity",
        "Signatures use controlled keys, trusted timestamps and bounded approval lifetimes.",
        "An expired approval reused, judged by a trusted timestamp, is rejected (roadmap R5).",
    ),
    Criterion(
        "A8",
        "Isolation and least privilege",
        "Agents work across authenticated boundaries with limited permissions.",
        "An AI-written test's network access is blocked by the sandbox (R3); an agent reaching "
        "another agent's scope is rejected (R4).",
    ),
    Criterion(
        "A9",
        "Workload neutrality",
        "A new workload uses the core without any change to core code.",
        "Needs the shared core (roadmap R4).",
    ),
    Criterion(
        "A10",
        "Software supply chain",
        "Dependencies, actions and builds are pinned, scanned and listed in an SBOM.",
        "No verifier challenge is planned; each repository's CI runs its own scan.",
    ),
    Criterion(
        "A11",
        "Evidence of effectiveness",
        "Every control has a passing test, drill or verifiable setting; gaps are explicit.",
    ),
)
