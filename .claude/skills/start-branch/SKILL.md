---
name: start-branch
description: The branching template - how to name, create and finish a branch in this repository. Use before changing files when on main or on an already merged branch, when starting a phase, feature, fix or experiment, or when a hook refuses a branch name.
---

# Start a branch

## Name

`<type>/<short-description>`: lowercase letters, digits and single hyphens, at most 50 characters after the slash.

| Type | For | Example |
|---|---|---|
| `feature/` | New behaviour. Phase work starts with `phase-N-` | `feature/phase-2-kb-shim` |
| `fix/` | Bug fixes | `fix/sync-job-conflict` |
| `docs/` | Documentation, plan and decisions only | `docs/routing-plan` |
| `chore/` | Tooling, CI, hooks, dependencies | `chore/update-ruff` |
| `spike/` | Experiments. The pull request keeps the findings, not the scripts | `spike/phase-1-cdk-floci` |

Pick the type by the main purpose of the change. The repository is public: no names of people or customers.

## Start

1. Run `git status`. If there is uncommitted work that does not belong to the new branch, ask the user what to do
   with it. Do not stash or discard it yourself.
2. For phase work, check in `docs/decisions.md` that the previous phase's gate has passed.
3. Create it from the latest `main`. `--no-track` stops a plain `git push` from aiming at `main`:

   ```bash
   git fetch origin
   git switch -c <type>/<short-description> --no-track origin/main
   ```

## Work

- One purpose per branch. If something unrelated needs changing, tell the user and use another branch.
- Commit and push only when the user has asked for it, or has approved a plan that includes it:
  `git push -u origin HEAD`.

## Finish

1. `make lint`, `make test` and `make test-integration` pass.
2. Open the pull request and fill in every section of `.github/pull_request_template.md`.
3. The user merges. Never merge it yourself.
4. After the merge, start a new branch for further work, even a small follow-up. Delete old branches only if the
   user asks.

## If a hook refuses the name

Rename it with `git branch -m <new-name>` and push again. The rule is in `.githooks/branch-name`; to add a type,
change it there, in this table, in `README.md` and in `tests/unit/test_branch_names.py`.
