#!/bin/sh
# SessionStart: tell Claude which parts of the local stack are running.
probe() { curl -sf -m 2 -o /dev/null "$2" && echo "- $1: up" || echo "- $1: DOWN"; }
echo "Local stack status:"
docker info >/dev/null 2>&1 && echo "- Docker: up" || echo "- Docker: DOWN (open Docker Desktop)"
probe "Floci :4566" http://localhost:4566/_floci/health
probe "KB shim :4570" http://localhost:4570/health
probe "Ollama :11434" http://127.0.0.1:11434/api/version
echo "Start it with 'make local-up'. The KB shim does not exist until phase 2."
"$(dirname "$0")/branch_status.sh"
[ "$(git -C "$(dirname "$0")" config core.hooksPath)" = ".githooks" ] || echo "Git hook protecting main and checking branch names is OFF: run 'make hooks'."
python3 "$(dirname "$0")/integration_report.py"
