#!/usr/bin/env python3
"""SessionEnd: run the integration tests in the background against a temporary Floci stack.

Claude Code gives SessionEnd hooks about 1.5 seconds and ignores their output, so this only
launches a detached process. The next session reports the result (see stack_status.sh).
Set KB_SKIP_INTEGRATION=1 to turn it off.
"""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])

if os.environ.get("KB_SKIP_INTEGRATION") == "1":
    sys.exit(0)

state = ROOT / ".integration"
state.mkdir(exist_ok=True)
# The lock in integration.py stops overlapping runs, so append rather than truncate a log in use.
log_path = state / "last.log"
if log_path.exists() and log_path.stat().st_size > 5_000_000:
    log_path.replace(state / "previous.log")
with log_path.open("a") as log:
    log.write("\n===== session ended, starting integration run =====\n")
    log.flush()
    subprocess.Popen(
        [sys.executable, str(ROOT / "scripts" / "integration.py")],
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,  # survive Claude Code exiting
    )
