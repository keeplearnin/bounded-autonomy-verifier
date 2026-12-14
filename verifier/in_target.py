"""Run by the target's own Python, never imported by the verifier.

The adoption probes drive hall_monitor.adopt through its command line wherever there is one.
Two steps have no command line, because the adopter's code is what takes them, so this small
script takes them, in the adopter's interpreter and through the public API only
(hall_monitor.adopt):

    python in_target.py prepare SOURCE DEST   # a throwaway copy of a configuration
    python in_target.py run CONFIG REF SCOPE [--change-instructions TEXT]

`prepare` writes a configuration beside DEST that keeps SOURCE's people and agents but puts the
governance directory and audit log in DEST's directory and drops every public key (so the
probes can sign with demo keys; the adopter's own keys are never needed or touched). It prints
each agent's ID, reference and owner as JSON.

`run` calls Governance.run once for the agent at REF, with an offline model that raises instead
of answering, so a run that passes every governance check stops at the model call and costs
nothing. With --change-instructions the agent's instructions gain TEXT after its approval was
recorded, as an edit to the agent's code would. It prints what happened as JSON:
`reached_model` (every check passed), or `refused` with the refusal's reason and how many times
the model was called.
"""

from __future__ import annotations

import argparse
import dataclasses
import importlib
import json
import sys
from pathlib import Path


def import_agent(reference: str):
    """The hall_monitor.adopt.Agent a configuration entry names (module:attribute). The
    verifier puts the configuration's directory on PYTHONPATH, as `record` searches it."""
    from hall_monitor.adopt import Agent

    module, _, attribute = reference.partition(":")
    agent = getattr(importlib.import_module(module), attribute, None)
    if not isinstance(agent, Agent):
        raise SystemExit(f"{reference} isn't a hall_monitor.adopt.Agent")
    return agent


class ModelReached(Exception):
    """The offline model was called: every governance check before it had passed."""


def prepare(source: Path, dest: Path) -> int:
    import yaml
    from hall_monitor.adopt import load_config

    raw = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise SystemExit(f"{source}: expected a mapping")
    raw["governance_dir"] = "governance"
    raw["audit_log"] = "var/audit.sqlite"
    for person in raw.get("people") or []:
        if isinstance(person, dict):
            person.pop("public_key", None)
    dest.write_text(yaml.safe_dump(raw, sort_keys=False))
    config = load_config(dest)
    agents = []
    for entry in config.agents:
        agent = import_agent(entry.agent)
        agents.append({"id": agent.id, "ref": entry.agent, "owner": entry.owner})
    approvers = [p.id for p in config.people if p.risk_approver]
    print(json.dumps({"agents": agents, "risk_approvers": approvers}))
    return 0


def run(config_path: Path, ref: str, scope: str, change: str | None) -> int:
    from hall_monitor.adopt import Governance, Refused, ScriptedProvider

    def answer(output_type, text):
        raise ModelReached

    agent = import_agent(ref)
    if change:
        agent = dataclasses.replace(agent, instructions=agent.instructions + "\n" + change)
    provider = ScriptedProvider(answer)
    with Governance.open(config_path, provider=provider) as gov:
        try:
            gov.run(agent, scope=scope, input="<ticket>verifier probe</ticket>", carries=[])
        except Refused as exc:
            out = {"outcome": "refused", "reason": exc.reason, "message": str(exc)[:300]}
        else:
            out = {"outcome": "answered"}  # the offline model never answers
    if provider.calls and out.get("reason") == ModelReached.__name__:
        out = {"outcome": "reached_model"}
    out["model_calls"] = provider.calls
    print(json.dumps(out))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    steps = parser.add_subparsers(dest="step", required=True)
    p = steps.add_parser("prepare")
    p.add_argument("source", type=Path)
    p.add_argument("dest", type=Path)
    r = steps.add_parser("run")
    r.add_argument("config", type=Path)
    r.add_argument("ref")
    r.add_argument("scope")
    r.add_argument("--change-instructions")
    args = parser.parse_args()
    if args.step == "prepare":
        return prepare(args.source, args.dest)
    return run(args.config, args.ref, args.scope, args.change_instructions)


if __name__ == "__main__":
    sys.exit(main())
