---
name: aws-release
description: Deploy the current branch to the AWS dev account and verify it.
disable-model-invocation: true
---

# Release to AWS dev

Available from phase 5, when the `make aws-*` targets are added. If they do not exist yet, say so and stop.

1. Require a clean working tree, and `make test` and `make lint` passing.
2. Show the account ID and region that will be used. Stop if the user does not confirm them.
3. Run `make aws-diff`. Summarize it, calling out replacements, deletions, IAM changes and new costs.
4. Ask for approval, then run `make aws-deploy`.
5. Run `make contract TARGET=aws` and the end-to-end tests.
6. Report what was deployed and each test result. If a check fails, show the output and propose a rollback; do
   not deploy again without approval.
