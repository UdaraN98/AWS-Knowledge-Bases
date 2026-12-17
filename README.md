# AWS Knowledge Bases

An AI agent that manages documents and answers questions from them, for several users with their own access rights.
It is built on Amazon Bedrock Knowledge Bases, AgentCore, Lambda and Aurora PostgreSQL (pgvector), and developed with
Claude Code against a fully local stack.

**Status: there is no application code yet.** The local stack, tests, CI and Claude Code setup work. What follows
under "How it will work" is the design.

| Phase | Goal | Status |
|---|---|---|
| 0 | Local stack, tests, CI and Claude Code setup | Done |
| 1 | Prove the risky parts with small tests | In progress |
| 2 | Database, core library and local Knowledge Base shim | Not started |
| 3 | Document API and ingestion | Not started |
| 4 | Agent | Not started |
| 5 | Deploy to AWS | Not started |
| 6 | Answer quality, alarms and tracing | Not started |

The details are in the [plan](docs/plan.md). The reasons behind the choices, and the Phase 1 results so far, are in
[decisions](docs/decisions.md).

## How it will work

```mermaid
flowchart LR
    user([User]) --> agent[Agent on AgentCore]
    agent --> model[Claude on Bedrock]
    agent --> api[HTTP API and Lambda]
    user --> api
    api --> kb[Bedrock Knowledge Base]
    api -- upload --> s3[(S3)]
    s3 --> router[Router picks a profile]
    router --> kb
    kb --> db[(Aurora PostgreSQL with pgvector)]
    api --> db
```

- **Access:** every document belongs to a space, and users are members of spaces. A search only covers the caller's
  spaces, taken from their verified sign-in and never from the model.
- **Document profiles:** reports, notes, tables and scans are each split in their own way. A decision model (Jev)
  picks the profile from a short text sample. If it is unsure or unavailable, the file type decides.
- **Syncing:** uploads, changes and deletions go through S3, and ingestion jobs copy them to the database. Search
  follows about a minute later.
- **Two environments, one codebase:** the same code runs locally and on AWS. From phase 5, merging to `main` deploys
  to AWS.

## Local setup (macOS)

You need Docker Desktop, [uv](https://docs.astral.sh/uv/) and Homebrew. The models need about 8 GB of disk. No AWS
account is needed.

```bash
brew install ollama node
make setup              # Python packages, Git hooks and local models
make local-up           # start the local AWS stack
make local-deploy       # deploy the app to it
make test               # unit tests
make test-integration   # integration tests on a temporary Floci stack
```

[Running the system locally](docs/local-stack.md) explains the deployed app and how to test it with Postman.
`make help` lists the other commands.

| Local service | Stands in for |
|---|---|
| [Floci](https://github.com/floci-io/floci), port 4566 | S3, SQS, Lambda, API Gateway, Cognito, Aurora, Bedrock `Converse` |
| Our Knowledge Base shim, port 4570 (phase 2) | Bedrock Knowledge Bases |
| [Ollama](https://ollama.com), port 11434 | Claude and Titan models |

Local answers show that the system works, not how good it is, because the local models differ from the ones on AWS.

## Repository

| Path | Contents |
|---|---|
| `docs/` | Plan, decisions and local guide |
| `postman/` | Postman collection for the local API |
| `tests/unit/`, `tests/integration/` | Tests; the integration tests run against Floci |
| `scripts/` | Local deployment, and the runner that gives integration tests their own temporary stack |
| `docker-compose.yml` | The local AWS stack |
| `CLAUDE.md`, `.claude/` | Rules, hooks, skills and a review agent for Claude Code |
| `.githooks/`, `.github/` | Push and branch-name checks, CI, pull request template |

## Contributing

Start a branch from the latest `main` and open a pull request. Name it `<type>/<short-description>`, in lowercase
with hyphens:

| Type | For | Example |
|---|---|---|
| `feature/` | New behaviour | `feature/phase-2-kb-shim` |
| `fix/` | Bug fixes | `fix/sync-job-conflict` |
| `docs/` | Documentation only | `docs/routing-plan` |
| `chore/` | Tooling, CI, dependencies | `chore/update-ruff` |
| `spike/` | Experiments whose scripts are thrown away | `spike/phase-1-cdk-floci` |

`make setup` turns on a Git hook that refuses pushes to `main` and to branches with other names; run `make hooks` to
turn on only that. Claude Code has its own hook that also stops it from skipping the Git one.

## Continuous integration

Pull requests run lint, unit tests and the integration tests on GitHub Actions. Tests that need a local model are
left out there, so run `make test-integration` before you open a pull request.

## Working with Claude Code

Open the repo in Claude Code and approve the `floci` MCP server when asked. The project settings point every AWS
command at the local stack, and a hook blocks commands that would reach a real account. This guards against
mistakes; it is not a security boundary.

The skills in `.claude/skills/` hold the steps for recurring work, such as starting a branch, changing how a document
type is split, or adding an agent tool. The `access-reviewer` agent checks changes that affect who can see what.

When a session ends, a hook starts a separate temporary Floci stack in the background, runs the integration tests
and removes the stack. It starts Docker Desktop if needed. The next session opens with the result, and the log is
in `.integration/last.log`. Set `KB_SKIP_INTEGRATION=1` to turn this off.
