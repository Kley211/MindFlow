# MindFlow MVP Release Checklist

## Core Gates

- [ ] Real scanned PDF indexed in documented Docker environment.
- [ ] Duplicate upload does not create an uncontrolled second build.
- [ ] Failed Job can be rebuilt while preserving the previous successful artifact.
- [ ] Deleted documents are absent from file streaming and vector retrieval.
- [ ] Knowledge-base answers contain valid page citations.
- [ ] Insufficient evidence produces a refusal without knowledge-base citations.

## Reliability and Operations

- [ ] PostgreSQL, Chroma and file storage backup manifest created.
- [ ] Backup restored and validated in an isolated environment.
- [ ] OCR, Embedding, Chroma and LLM failure drills recorded.
- [ ] p95 latency, OCR failure rate, Citation Hit Rate, refusal rate and estimated cost recorded.

## Release Decision

- [ ] `scripts/phase7-release-check.ps1` passes.
- [ ] Known issues reviewed.
- [ ] Postmortem draft updated.
- [ ] V1 release tag approved manually.
