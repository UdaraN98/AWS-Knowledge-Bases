---
name: document-profiles
description: How to add or change a document profile - the data source, chunking and parsing used for one kind of document - and the router that picks it. Use when search quality for a document type is poor, when a new document type is needed, or when changing chunk sizes, parsing, routing options or the confidence threshold.
---

# Document profiles

A profile is one kind of document with its own Bedrock data source, S3 prefix, chunking and parsing. The code is
built in phase 2; until then this describes how to build it.

| Profile | For | Chunking to start with |
|---|---|---|
| `report` | Long reports and manuals | Hierarchical: parent about 1500 tokens, child about 300 |
| `prose` | Notes, Markdown, plain text | Semantic |
| `table` | FAQs, CSV, spreadsheets | None: the route Lambda writes one S3 file per row or entry |
| `scan` | Scans and PDFs full of tables | Hierarchical or fixed, with model-based parsing |

`src/kb_core/profiles.py` is the only definition. CDK, the shim, the router and the tests read it; never repeat a
chunk size or prefix anywhere else.

## Change a profile

Bedrock cannot change the chunking of an existing data source. Editing it in place makes CloudFormation replace
the data source.

1. Say what is wrong, with example questions that fail. If the document went to the wrong profile, fix the
   routing instead.
2. Add a new version next to the old one, such as `report-v2`, with its own S3 prefix and data source.
3. Write the contract test for the new chunking, then make the shim pass it (see the `kb-contract` skill).
4. Move the documents: copy each file and its `.metadata.json` to the new prefix, sync, and check that it is
   indexed. Only then delete the old file and sync the old data source. Until that ends, a document has chunks in
   both, so search must return only those of its current data source.
5. Remove the old version in a later pull request, once nothing uses it.
6. List in the pull request which documents are ingested again. On AWS that costs money.

## Add a profile

Do the same from step 2, and also:
- describe it in one sentence that does not overlap with the other profiles, because the router chooses by it;
- add synthetic examples to the labeled routing set;
- check the limit on data sources per Knowledge Base, remembering that versions count too.

## Change the router

- It may only choose a profile from the list. Anything else, low confidence, an error or a timeout means the
  default profile for the file type, and ingestion continues.
- Send the text sample and layout facts only: no file name, user or space.
- Pin the model version, and record it with each decision.
- Tests use `FakeRouter`. `make router-eval` calls the real service: run it only with the user's approval, only on
  synthetic documents, and with the key from the environment.

Finish with a review by the `access-reviewer` agent.
