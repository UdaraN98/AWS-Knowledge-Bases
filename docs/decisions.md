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

## Phase 1 results

Not run yet.
