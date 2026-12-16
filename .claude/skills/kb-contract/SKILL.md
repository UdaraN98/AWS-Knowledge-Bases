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
4. Write the same table and columns that AWS writes (`bedrock_integration.bedrock_kb`), for every data source.
5. Ingest only through ingestion jobs. A job compares the data source's S3 prefix with what it indexed last time,
   then adds, updates and removes vectors. It ignores files outside the prefix.
6. Keep jobs asynchronous: return `STARTING`, reach `COMPLETE` or `FAILED` later, with the document counts. Callers
   must poll, as on AWS.
7. Read metadata from each file's `<file>.metadata.json` into `custom_metadata`. A change to only that file counts
   as a change to the document.
8. A data source's chunking is fixed when it is created. Reject an update that changes it.
9. Run each contract test against the shim first. `make contract TARGET=aws` needs the user's approval.

Points 5 to 7 come from the AWS documentation. Phase 1 checks them on real AWS, along with what a second job does
while one is running; correct this list if AWS behaves differently.

When the two disagree, AWS is right: change the shim and add the case as a contract test. Do not compare
scores or ranking, because the embedding models differ.
