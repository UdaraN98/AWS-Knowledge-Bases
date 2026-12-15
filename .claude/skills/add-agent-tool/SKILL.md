---
name: add-agent-tool
description: Steps for adding or changing a tool the document agent can call. Use when the agent needs a new capability such as listing, searching, moving or deleting documents.
---

# Add an agent tool

Tools never touch AWS services directly. They call our HTTP API with the user's JWT, so the API stays the one
place that decides access.

1. **Access tests first** in `tests/`: the allowed role succeeds, a lower role gets 403, and a non-member gets
   404 so that the document's existence is not revealed.
2. **Core function** in `src/kb_core/`, taking the verified caller as its first argument.
3. **API route** in `services/api/`. Take the caller from the JWT claims only.
4. **Agent tool** in `agent/`. The docstring is what the model reads: say when to use the tool and what it
   returns. Do not add user, role or filter arguments; the model must not choose them.
5. **Confirmation:** anything that changes or deletes data raises a Strands interrupt and continues only after
   the user agrees. Test the declined path.
6. Run the `access-reviewer` agent on the diff, then `make test`.
