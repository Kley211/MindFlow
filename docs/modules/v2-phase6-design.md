# V2 Phase 6 Backup and Governance Design

## Current Baseline

The repository retains the V1.1 PostgreSQL, Chroma and file-storage backup script and the V2 private deployment volumes. Authentication and ownership migrations are reversible and covered by Alembic downgrade/re-upgrade tests.

## Missing Release Evidence

A V2 joint manifest with checksums, application/migration/index versions, isolated two-user restoration and Citation/page validation has not been completed. User retention and administrator hard-delete policy also require an explicit product decision.

Historical vectors now have a bounded repair command that copies authoritative
user ownership from PostgreSQL into Chroma metadata without rerunning OCR or
embedding. The command supports a dry run, batched updates, missing-vector
detection and post-write verification. Execution against the real deployment
remains release evidence and must be preceded by a joint backup.

## Test Evidence

Alembic repeatability and downgrade/re-upgrade passed as part of the 83-test regression. This does not replace an isolated restore drill.

## Gate

Phase 6 release gate remains blocked. A backup file existing is not considered recovery evidence.
