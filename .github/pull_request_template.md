<!--
For AI agents and people. Write for a reviewer who has not seen your conversation or plan.
- Fill in every section. If one does not apply, write "None" and why. Delete these comments.
- Report only what you actually ran. "Should work" belongs under "Not tested".
- This repository is public: no account IDs, tokens, personal details or document contents.
-->

## Summary

<!-- Two or three sentences: what this changes, why, and the request or plan phase it comes from. -->

## Changes

<!-- What behaves differently now, grouped by area. Do not list every file. -->

-

## Assumptions

<!-- Anything you took as true without it being stated or checked. Say what breaks if it is wrong. -->

| Assumption | Checked? | If it is wrong |
|---|---|---|
| | | |

## Decisions

<!-- Choices a reviewer might question: what you chose, the alternative, and why.
     Copy lasting ones to docs/decisions.md. Mark anything you need the reviewer to decide. -->

-

## Testing

| Check | Result |
|---|---|
| `make lint` | |
| `make test` | |
| `make test-integration` (includes the model tests CI leaves out) | |

**Not tested:** <!-- Skipped tests, cases only reasoned about, anything that needs real AWS. -->

## Risk

<!-- What could go wrong, who would notice, and how to undo it. -->

- [ ] Touches sign-in, access filters, SQL, ingestion metadata, routing or agent tools. If so, `access-reviewer` was run
      and its findings are listed here.
- [ ] Changes document routing or a profile's chunking. If so, say which documents must be ingested again.
- [ ] Changes AWS resources, permissions or cost.
- [ ] Adds or upgrades a dependency, image or GitHub Action.

## Where to look first

<!-- The one or two places that most need a careful read, with file paths. -->

## Authorship

<!-- Which parts an AI agent wrote, with the tool and model, and what a person has reviewed so far. -->
