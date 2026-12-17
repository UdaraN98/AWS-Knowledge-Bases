---
name: local-stack
description: Start, reset, inspect and troubleshoot the local AWS stack (Floci, Knowledge Base shim, Ollama). Use when a local AWS call fails, when containers or ports misbehave, or when a clean state is needed.
---

# Local stack

| Need | Do |
|---|---|
| Status | `make local-status` |
| Start | `make local-up` |
| Deploy the app, demo user and Postman environment | `make local-deploy` (again after any reset) |
| Try every API request | `make test-postman` |
| Clean state, containers kept | `curl -X POST http://localhost:4566/_floci/state/reset` |
| Clean state, full restart | `make local-down && make local-up` |
| Integration tests | `make test-integration`; one test: `make test-integration PYTEST_ARGS="-k pgvector"` |
| Last background run | `.integration/last.json`, `last.log` and `floci.log` in the same folder |
| Floci logs | `docker compose logs --tail 100 floci` |
| Ollama logs | `tail -50 ~/.ollama/logs/kb-serve.log` |
| Inspect resources | the `floci` MCP tools (`list_resources`, `get_resource`, `querySql`) |

State is in memory: stopping Floci deletes all local resources.

## Diagnose in this order

1. `make local-status`. Fix anything that is DOWN first.
2. `aws sts get-caller-identity` must show account `000000000000`. Any other account means the local settings
   are not loaded: stop and restart Claude Code.
3. Containers started by Floci (Lambda, Postgres) are listed by `docker ps`. Read their logs directly.
4. Inside containers, `localhost` is the container itself. Use `floci:4566`, and `host.docker.internal` for
   services on the Mac.

A 501 or `UnsupportedOperation` is a gap in Floci, not a configuration error. Check
https://floci.io/floci/services/ and record any workaround in `docs/decisions.md`.
