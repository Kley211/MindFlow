# V2 Phase 6 Backup and Governance Design

## Current Baseline

The repository retains the V1.1 PostgreSQL, Chroma and file-storage backup script and the V2 private deployment volumes. Authentication and ownership migrations are reversible and covered by Alembic downgrade/re-upgrade tests.

## Implemented In Beta 2

The repository now creates a joint PostgreSQL, Chroma, and file-storage backup
inside a maintenance window. Its manifest records artifact hashes and sizes,
application, migration, index, collection, Git, and Compose project versions.
The manifest also records the exact running API image ID.
The isolated restore command validates two-user ownership chains, source file
checksums, extraction artifacts, active vector metadata, and Citation page and
character provenance before reporting success.

Historical vectors now have a bounded repair command that copies authoritative
user ownership from PostgreSQL into Chroma metadata without rerunning OCR or
embedding. The command supports a dry run, batched updates, missing-vector
detection and post-write verification. Execution against the real deployment
remains release evidence and must be preceded by a joint backup.

## Test Evidence

The automated isolated drill passed with two users, two Citation snapshots, a
real PostgreSQL custom dump, real Chroma volume archive, and real file-storage
archive. Alembic repeatability and downgrade/re-upgrade remain covered by the
existing regression suite.

## Remaining Product Decision

User retention periods and the administrator hard-delete policy still require
an explicit product decision. The backup implementation does not choose or
silently enforce a retention policy.

## Gate

Phase 6 implementation is complete. The release gate remains blocked until the
same drill is executed against a real private-deployment backup and its
`restore-result.json` is archived as release evidence. A test fixture passing is
not production recovery evidence.
