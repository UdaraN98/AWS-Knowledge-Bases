#!/bin/sh
# PostToolUse: format and lint-fix the Python file that was just edited.
file=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))')
ruff="$CLAUDE_PROJECT_DIR/.venv/bin/ruff"
case "$file" in "$CLAUDE_PROJECT_DIR"/*.py) ;; *) exit 0 ;; esac
[ -x "$ruff" ] && [ -f "$file" ] || exit 0
"$ruff" format --quiet "$file"
# Leave unused imports alone: they are often added one edit before they are used.
"$ruff" check --quiet --fix --unfixable F401 "$file" >&2 || exit 2
