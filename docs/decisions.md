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

## One data source per kind of document

Bedrock fixes chunking when a data source is created; changing it replaces the data source. Manuals, notes, tables
and scans need different chunking, so each has its own data source in one Knowledge Base. Profiles are versioned
(`report-v1`): a change creates a new data source and re-ingests that profile's documents. All of them share one
vector table, so the access filter covers them together.

## An external decision model picks the profile

Chosen by the project owner over rules, an LLM on Bedrock and a trained classifier. The model is Jev (TypeSafe
AI), in early access since September 2026. It receives a short text sample and layout facts, never the file name.

- Its answer is only a probability, so low confidence, errors and timeouts fall back to a default by file type.
- It picks from our fixed list and never affects access. A wrong answer means worse search, not a leak.
- The provider is chosen in Phase 1 and must offer no-retention and no-training. If none does, we use rules only.

## S3 sync instead of direct ingestion

Each data source reads one S3 prefix, and ingestion jobs copy changes into Postgres. S3 is then the one record of
what should be indexed, and a full sync repairs a lost event. The alternative, `IngestKnowledgeBaseDocuments`,
indexes sooner but has nothing to repair from.

The cost is delay: deleted or moved documents stay searchable until the next sync. Search results are therefore
also checked against the `documents` table.

## Cloud deployment is automatic, into an existing account

Chosen by the project owner over an approval step and over a separate account. It starts in Phase 5: merging to
`main` deploys. Nobody reviews the infrastructure change at that point, so the job refuses to delete or replace
anything that holds data, and its role is limited to this project's resources.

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

## Branch names are enforced by hooks

Branches are `<type>/<short-description>`; the `start-branch` skill has the details. The rule is code in one place,
`.githooks/branch-name`. The Git hook applies it to every push, and the Claude hook when a branch is created, so a
bad name is caught before there is work on it. GitHub does not check names, so branches made on its website are
not covered.

## Using CDK with Floci

Found by deploying linked database, sign-in and API stacks, twice, and destroying them (Floci 2.7.0, CDK CLI
2.1151.0). `infra/` must follow these:

- **Token issuer:** use `HttpJwtAuthorizer` with the user pool's `user_pool_provider_url`. `HttpUserPoolAuthorizer`
  hardcodes the issuer's AWS address, so Floci refuses every valid token.
- **S3 address:** deploy with `AWS_ENDPOINT_URL_S3=http://s3.localhost.floci.io:<port>`. CDK puts the bucket name in
  the host, and `<bucket>.localhost` does not resolve on macOS. The name is public DNS for 127.0.0.1, so a deploy
  needs DNS.
- **Emptying buckets:** `auto_delete_objects` fails on Floci, because its certificate does not cover bucket names in
  the host. Our buckets are kept on destroy anyway.
- **Running CDK:** run it from the app's folder with a `cdk.json`. A quoted `--app` breaks when the path has a space.

By default Floci does not enforce IAM policies, so a deploy that works locally can still lack a permission on AWS.
`FLOCI_SERVICES_IAM_ENFORCEMENT_ENABLED=true` turns enforcement on. In one trial it caught a Lambda in our own tests
that has no S3 permission, but it also refused CDK's asset upload and presigned uploads, for reasons not yet looked
into. It stays off for now. Try it again in Phase 3, when the real Lambdas exist; until then IAM is only proven in
Phase 5.

## Phase 1 results

| Check | Result |
|---|---|
| pgvector through Floci's Data API | Works, with the table and indexes AWS documents |
| Tool calls by `qwen3.5:9b` through Floci `Converse` | One tool round trip works. Longer conversations not tested. Thinking counts towards `maxTokens`: a one-sentence answer used 735 to over 1,024 tokens, and hitting the limit gives an empty answer |
| HTTP API accepts Floci's Cognito tokens and refuses bad ones | Works, with TLS enabled (above) |
| Lambda container reaches Floci | Works. Reaching the shim is tested once it exists |
| CDK (Python) deploys to Floci | Works, so no separate local setup script is needed. `tests/integration/test_cdk.py` keeps checking it |
| S3 data source per profile, synced into Aurora | Not tested yet; needs real AWS |
| Jev provider and its data terms | Not chosen yet |
| Data sources allowed per customer-managed Knowledge Base | Limit not found in the documentation yet |
