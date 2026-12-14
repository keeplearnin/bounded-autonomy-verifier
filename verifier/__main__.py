"""python -m verifier --hall-monitor DIR --vigilant-engine DIR [--json FILE] [--offline]

Runs the Phase 1 challenges and prints one line per result. Exit 0 when nothing FAILED or
ERRORED; NOT_COVERED rows are listed and counted, never treated as passes.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from verifier.challenges import phase1
from verifier.core import Status


def _commit(directory: Path | None) -> str | None:
    if directory is None:
        return None
    out = subprocess.run(
        ["git", "-C", str(directory), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return out.stdout.strip() or None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m verifier", description=__doc__)
    parser.add_argument("--hall-monitor", type=Path)
    parser.add_argument("--vigilant-engine", type=Path)
    parser.add_argument("--json", type=Path, help="write the results here")
    parser.add_argument("--offline", action="store_true", help="skip the GitHub ruleset check")
    args = parser.parse_args(argv)
    hm_dir = args.hall_monitor.resolve() if args.hall_monitor else None
    ve_dir = args.vigilant_engine.resolve() if args.vigilant_engine else None

    results = phase1(hm_dir, ve_dir, online=not args.offline)
    for r in results:
        print(f"{r.status:<11} {r.target:<16} {r.criterion:<3} {r.challenge}: {r.detail}")
    counts = Counter(str(r.status) for r in results)
    print(", ".join(f"{counts.get(str(s), 0)} {s}" for s in Status))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(
                {
                    "at": datetime.now(UTC).isoformat(timespec="seconds"),
                    "targets": {
                        "hall-monitor": _commit(hm_dir),
                        "vigilant-engine": _commit(ve_dir),
                    },
                    "counts": dict(counts),
                    "results": [r.as_dict() for r in results],
                },
                indent=2,
            )
            + "\n"
        )
    return 1 if counts.get("FAIL") or counts.get("ERROR") else 0


if __name__ == "__main__":
    sys.exit(main())
