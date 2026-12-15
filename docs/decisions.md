# Decisions

## Local AWS: Floci plus our own Knowledge Base shim

Checked against Floci 2.7.0 and AWS Emulator v1.0.1241 in December 2026, from their docs and source.

- Floci forwards `Converse` to Ollama and runs real Postgres, but has no `bedrock-agent` or
  `bedrock-agent-runtime` API.
- AWS Emulator has both APIs, but ranks by word frequency, does not write to the vector store the knowledge
  base names, and answers `Converse` with fixed text.

Revisit if Floci ships Knowledge Bases (floci-io/floci#11201).

## Customer-managed Knowledge Base on Aurora

AWS recommends its managed Knowledge Base for new work. We use a customer-managed one because PostgreSQL with
pgvector is a project requirement.

## Documents belong to one space

Access is decided by space membership in Postgres, and chunks only carry `space_id`. Changing who can see a
space then needs no re-ingestion.

## CDK in Python, agent on AgentCore Runtime

Chosen by the project owner over Terraform/SAM and over Lambda-only or AgentCore Harness.

## Integration tests run after each session, on their own stack

`SessionEnd` hooks get about 1.5 seconds and cannot report back, so the hook starts a detached run and the next
`SessionStart` reports it. The run uses a separate stack (`kb-itest`, port 4567) so it starts clean and cannot
disturb the development stack or a session opened in the meantime.

## CI leaves out the model tests

GitHub's hosted runners have no GPU, and the chat model is about 7 GB. CI runs everything except tests marked
`model`; those run locally, including after each session. The integration job uses an ARM runner because the
Lambda functions are built for arm64.

## Floci runs with TLS enabled

Its HTTP APIs only fetch a Cognito pool's signing keys over HTTPS, and only from a private address when
`FLOCI_SECURITY_ALLOW_PRIVATE_JWT_TARGETS` is set. Without both, every valid token is refused. Host tools keep
using HTTP on the same port.

## Phase 1 results

| Check | Result |
|---|---|
| pgvector through Floci's Data API | Works, with the table and indexes AWS documents |
| Tool calls by `qwen3.5:9b` through Floci `Converse` | One tool round trip works. Longer conversations not tested |
| HTTP API accepts Floci's Cognito tokens and refuses bad ones | Works, with TLS enabled (above) |
| Lambda container reaches Floci | Works. Reaching the shim is tested once it exists |
| CDK (Python) deploys to Floci | Not tested yet |
