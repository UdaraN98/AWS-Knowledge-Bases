---
name: kb-contract
description: Rules for building or changing the local Knowledge Base shim (local/kb_shim) so it stays faithful to Amazon Bedrock. Use when adding a Knowledge Bases operation, filter operator or file type, or when local and AWS retrieval differ.
---

# Knowledge Base shim contract

The shim stands in for `bedrock-agent` and `bedrock-agent-runtime`. It is only useful if code that works
against it also works on AWS. It is built in phase 2; until then this describes how to build it.

1. Implement an operation only when the app calls it.
2. Take request and response shapes from the botocore service model, not from memory. Contract tests call the
   shim through boto3 and validate raw responses against that model.
3. Reject anything unsupported with `ValidationException`. Never ignore a field: a filter that is silently
   dropped leaks documents.
4. Write the same table and columns that AWS writes (`bedrock_integration.bedrock_kb`).
5. Keep ingestion asynchronous: return `STARTING`, reach `INDEXED` later. Callers must poll, as on AWS.
6. Run each contract test against the shim first. `make contract TARGET=aws` needs the user's approval.

When the two disagree, AWS is right: change the shim and add the case as a contract test. Do not compare
scores or ranking, because the embedding models differ.
