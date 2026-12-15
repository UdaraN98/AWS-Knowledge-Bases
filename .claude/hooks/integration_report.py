#!/usr/bin/env python3
"""Print one short report of the last integration run. Used by the SessionStart hook."""

import fcntl
import json
import os
import sys
from pathlib import Path

state = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2]) / ".integration"
try:
    last = json.loads((state / "last.json").read_text())
except (OSError, ValueError):
    print("Last integration run: none yet")
    sys.exit(0)


def in_progress() -> bool:
    try:
        with (state / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False


status = last.get("status")
if status == "running":
    status = "still running" if in_progress() else "DID NOT FINISH"
elif status in {"failed", "not_run"}:
    status = status.upper().replace("_", " ")
counts = ", ".join(f"{last[k]} {k}" for k in ("passed", "failed", "skipped") if last.get(k))
when = f"commit {last.get('commit')}, {last.get('started')}"
print(f"Last integration run: {status}{f' ({counts})' if counts else ''}, {when}")
for name in last.get("failed_tests", []):
    print(f"  - failed: {name}")
for reason in last.get("skip_reasons", []):
    print(f"  - skipped: {reason}")
if last.get("detail"):
    print(f"  - {last['detail']}")
if status in {"FAILED", "NOT RUN", "DID NOT FINISH"}:
    print("  Tell the user. Log: .integration/last.log. Reproduce with 'make test-integration'.")
