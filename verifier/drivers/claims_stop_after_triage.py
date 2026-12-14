"""Driver run inside a sandbox copy of hall-monitor, in hall-monitor's own environment.

It drives the real claims workflow (hall_monitor.claims.workflow: build_graph and ClaimWorkflow,
as open_workflow builds them) in the automatic rollout mode, with the offline demo's scripted
model (the answer key) as the only stand-in, in two separate processes:

    triage  submit one claim; the graph pauses once triage has finished (interrupt_after), with
            the checkpoint saved to disk, before the automatic decision is made
    resume  continue the same claim from its checkpoint to the end

Between the two the verifier may stop an agent with hall-monitor's own kill switch command. The
only thing the driver adds to what open_workflow does is the pause; nothing in the target is
patched. Prints one JSON line with the claim's status.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

from hall_monitor.claims.data import iter_claims, load_policy_wording
from hall_monitor.claims.gateway import claims_gateway
from hall_monitor.claims.rollout import RolloutMode
from hall_monitor.claims.workflow import ClaimWorkflow, build_graph, checkpoint_serializer
from hall_monitor.governance.audit import AuditLog
from hall_monitor.panel.demo import _ScriptedMessages
from hall_monitor.registry import DEFAULT_REGISTRY_DIR, Registry
from langgraph.checkpoint.sqlite import SqliteSaver


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=["triage", "resume"])
    parser.add_argument("--claim", default="claim_001")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    claim = next(c for c in iter_claims() if c.claim_id == args.claim)
    registry = Registry.from_dir(DEFAULT_REGISTRY_DIR)
    args.out.mkdir(parents=True, exist_ok=True)
    audit = AuditLog(args.out / "audit.sqlite")
    conn = sqlite3.connect(str(args.out / "checkpoints.sqlite"), check_same_thread=False)
    error = None
    try:
        saver = SqliteSaver(conn, serde=checkpoint_serializer())
        app = build_graph(
            registry=registry,
            gateway=claims_gateway(registry),
            wording=load_policy_wording(),
            audit=audit,
            client=SimpleNamespace(messages=_ScriptedMessages(claim.claim_id)),
            rollout_mode=RolloutMode.AUTO,
        ).compile(checkpointer=saver, interrupt_after=["triage"])
        workflow = ClaimWorkflow(app, saver, audit)
        config = {"configurable": {"thread_id": claim.claim_id}}
        try:
            if args.phase == "triage":
                app.invoke({"claim": claim.model_dump(mode="json")}, config)
            else:
                app.invoke(None, config)
        except ValueError as exc:  # a step refused; the status says what stands
            error = str(exc)
        snapshot = app.get_state(config)
        status = workflow.status(claim.claim_id)
        result = snapshot.values.get("result") or {}
        print(
            json.dumps(
                {
                    "state": status.get("state"),
                    "next": list(snapshot.next),
                    "triage_route": (result.get("routing") or {}).get("route"),
                    "decided_by": (status.get("final") or {}).get("decided_by"),
                    "error": error,
                }
            )
        )
    finally:
        conn.close()
        audit.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
