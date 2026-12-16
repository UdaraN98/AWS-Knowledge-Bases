# AWS Knowledge Bases

Multi-user document management and retrieval with an AI agent, built on Amazon Bedrock Knowledge Bases, AgentCore,
Lambda and Aurora PostgreSQL (pgvector). It is developed with Claude Code against a fully local stack.

**Status:** phase 0 (setup) of the [plan](docs/plan.md). There is no application code yet.

## Local setup (macOS)

You need Docker Desktop, [uv](https://docs.astral.sh/uv/) and Homebrew. The models need about 8 GB of disk.

```bash
brew install ollama node
npm install -g aws-cdk
make setup      # Python packages and local models
make local-up   # start the local AWS stack
make test               # unit tests
make test-integration   # integration tests on a temporary Floci stack
```

`make help` lists the other commands. No AWS account is needed for local work.

| Local service | Stands in for |
|---|---|
| [Floci](https://github.com/floci-io/floci), port 4566 | S3, SQS, Lambda, API Gateway, Cognito, Aurora, Bedrock `Converse` |
| Our Knowledge Base shim, port 4570 (phase 2) | Bedrock Knowledge Bases |
| [Ollama](https://ollama.com), port 11434 | Claude and Titan models |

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

When a session ends, a hook starts a separate temporary Floci stack in the background, runs the integration tests
and removes the stack. It starts Docker Desktop if needed. The next session opens with the result, and the log is
in `.integration/last.log`. Set `KB_SKIP_INTEGRATION=1` to turn this off.
