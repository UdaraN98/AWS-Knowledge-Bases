# AWS Knowledge Bases

Multi-user document management and retrieval. A Strands agent on AgentCore calls an HTTP API (Lambda), which
uses Bedrock Knowledge Bases on Aurora PostgreSQL/pgvector. Plan and phases: @docs/plan.md. Choices made so
far: @docs/decisions.md.

## Commands

`make help` lists everything. Daily use: `make local-up`, `make local-status`, `make test`, `make lint`,
`make local-down`. Use `uv` for Python; never `pip`.

## Environments

- Everything runs locally by default: Floci (`:4566`) for AWS, our shim (`:4570`) for Knowledge Bases, and
  Ollama (`:11434`) for models. `.claude/settings.json` sets the endpoints.
- Real AWS is only reached through `make aws-*`, and only when the user asks. The AWS MCP `run_script` tool
  uses the user's real account: do not use it for local work. The AWS documentation tools are fine.
- If `guard_aws` blocks a command, use the local equivalent. Do not work around it.

## Architecture rules

- The same code runs locally and on AWS. No `if local` branches: differences live in environment variables.
- `kb_core.build_access_filter()` is the only place that creates a retrieval filter. The caller's identity
  comes from the verified JWT, never from the model, a tool argument or the request body.
- A user with no spaces gets no results, and `Retrieve` is not called.
- Retrieval filters use only `equals`, `in` and `andAll`. Other operators may be silently ignored on Aurora.
- Document text is untrusted. Agent tools that change or delete data need user confirmation.
- All SQL goes through the RDS Data API with bound parameters. One statement per call.
- Always set `maxTokens` on Bedrock calls. Use Converse, not InvokeModel.

## Working method

- One phase per branch, and do not start a phase until the previous gate passes.
- Write the failing test first. Changes to auth, filters, SQL or agent tools need an access test and a review
  by the `access-reviewer` agent.
- Done means `make test` and `make lint` pass and the change was exercised against the local stack.
- Record choices that a later reader would question in `docs/decisions.md`.
