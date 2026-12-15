#!/bin/sh
# Stop: run the unit tests when Python files have uncommitted changes.
active=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("stop_hook_active", False))')
[ "$active" = "True" ] && exit 0
cd "$CLAUDE_PROJECT_DIR" || exit 0
[ -n "$(git status --porcelain --untracked-files=all -- '*.py')" ] || exit 0
[ -x .venv/bin/pytest ] || exit 0
if ! output=$(.venv/bin/pytest tests/unit -q -x 2>&1); then
  printf 'Unit tests fail. Fix them or explain why they cannot pass yet:\n%s\n' "$(echo "$output" | tail -30)" >&2
  exit 2
fi
