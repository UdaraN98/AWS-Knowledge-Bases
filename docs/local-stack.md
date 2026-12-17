# Running the system locally

Start everything on your Mac, deploy the app to it, and call the API from Postman. No AWS account is used.

**What runs today.** The document API, search and the agent do not exist yet (phases 2 to 4 of the [plan](plan.md)).
`make local-deploy` deploys a small test app that already has the real shape: sign-in, an API, uploads and a
database. The same commands will deploy the real app once it exists.

## Start

Do the [setup in the README](../README.md#local-setup-macos) once. Then, with Docker Desktop open:

```bash
make local-up       # Floci and Ollama
make local-deploy   # the app, a demo user and the Postman environment
make test-postman   # run every Postman request from the terminal
```

`make local-status` shows what is running. The Knowledge Base shim is reported as DOWN until phase 2.

| Part | Address |
|---|---|
| All AWS services (Floci) | `http://localhost:4566`, region `us-east-1`, access key and secret `test` |
| App API | `http://<api id>.execute-api.localhost.floci.io:4566`, printed by `make local-deploy` |
| Local models (Ollama) | `http://localhost:11434` |

## What is deployed

```mermaid
flowchart LR
    postman([Postman]) -- sign in --> cognito[Cognito]
    postman -- token --> api[HTTP API] --> list[List Lambda] --> db[(PostgreSQL with pgvector)]
    postman -- upload --> s3[(S3 incoming/)] --> sqs[SQS] --> ingest[Ingest Lambda] --> db
```

Three CloudFormation stacks: `probe-data`, `probe-auth` and `probe-api`. The code is in
`tests/integration/cdk_probe/`.

## Test with Postman

1. Import both files from the `postman/` folder: `local.postman_collection.json` and
   `local.postman_environment.json`. `make local-deploy` creates the second one.
2. Select the environment **AWS Knowledge Bases (local)**.
3. Send the requests from top to bottom, or run the whole collection. **Sign in** saves the token that the others use.

| Folder | Request | Expect |
|---|---|---|
| 1. Local stack | Floci is running | 200 |
| 2. Sign in | Wrong password is refused | 400 |
| | Sign in | 200 and an access token |
| 3. Uploads | Upload a document | 200 |
| | List uploads | 200 with the uploaded file, after a few seconds |
| | No token is refused | 401 |
| | Forged token is refused | 401 |
| 4. Models | Ask the local model | 200 and a short answer; the first call can take a minute |

When you send **List uploads** yourself right after an upload, the file may be missing and no test result appears. Wait
a few seconds and send it again. The collection runner repeats it for you.

Every deploy sets a new password, and a restarted stack has new addresses, so the environment file is not committed.
Import it again after each `make local-deploy`.

## Change, reset and stop

| Need | Do |
|---|---|
| Deploy a code change | `make local-deploy`; the data is kept |
| Start from nothing | `make local-down && make local-up && make local-deploy` |
| Stop | `make local-down`. This deletes all local data |

## When something fails

| Symptom | Cause and fix |
|---|---|
| `Floci is not running` | `make local-up` |
| Requests fail after a restart | The old environment is still selected in Postman. Run `make local-deploy` and import the file again |
| `getaddrinfo ENOTFOUND ...localhost.floci.io` | That name is public DNS for `127.0.0.1`, so it needs a working internet connection and a DNS server that allows it |
| 401 from **List uploads** | The token has expired. Send **Sign in** again |
| The model answers with empty text | It spent the whole token limit on thinking. Raise `maxTokens` |
| Anything else | `docker compose logs --tail 100 floci` |

## What this does not prove

Floci does not check IAM permissions by default, and the local models are not the ones used on AWS. See
[decisions](decisions.md) for what is only tested on AWS.
