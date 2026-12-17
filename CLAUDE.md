# AWS Knowledge Bases

Multi-user document management and retrieval. A Strands agent on AgentCore calls an HTTP API (Lambda), which
uses Bedrock Knowledge Bases on Aurora PostgreSQL/pgvector. Plan and phases: @docs/plan.md. Choices made so
far: @docs/decisions.md.

## Commands

`make help` lists everything. Daily use: `make local-up`, `make local-deploy`, `make local-status`, `make test` (unit
tests), `make test-integration`, `make lint`, `make local-down`. Use `uv` for Python; never `pip`.

Integration tests run on their own temporary Floci stack (port 4567), so they never touch the development stack.
They also run in the background when a session ends; the next session starts with the result. If that reports a
failure, tell the user before starting other work.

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
- Each kind of document has its own data source, because chunking cannot change after creation. Change a profile
  only through the `document-profiles` skill.
- Documents reach the Knowledge Base only by changing S3 and syncing, never by direct ingestion. Deleted and moved
  documents stay searchable until the sync ends, so check results against the `documents` table as well.
- The document router (Jev) only picks a profile. It never affects access, never receives the file name, and its
  failure never blocks ingestion. Its key never goes in the repo, settings or tests; tests use `FakeRouter`.
- All SQL goes through the RDS Data API with bound parameters. One statement per call.
- Always set `maxTokens` on Bedrock calls. Use Converse, not InvokeModel.

## Working method

- Never push to `main`. Before changing files, use the `start-branch` skill to create a branch named
  `<type>/<short-description>`, then open a pull request, even for a one-line change. Hooks enforce both; if one
  blocks you, fix the branch.
- One phase per branch, and do not start a phase until the previous gate passes.
- Write the failing test first. Changes to auth, filters, SQL, ingestion metadata, routing or agent tools need an
  access test and a review by the `access-reviewer` agent.
- Done means `make test`, `make test-integration` and `make lint` pass. New use of an AWS service needs an
  integration test.
- Pull requests follow `.github/pull_request_template.md`. `gh pr create --body` skips the template, so read it and
  fill in every section yourself, including assumptions and what was not tested. Update it when the PR changes.
- A new or changed API route also changes `postman/local.postman_collection.json` and `docs/local-stack.md`.
- Record choices that a later reader would question in `docs/decisions.md`.
