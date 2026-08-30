# V2 Phase 2 User Isolation Design

## Enforcement

- `owner_id` is present on Project, Document, DocumentJob, ChatSession, ChatMessage and Note.
- Historical rows are backfilled from the initial administrator and parent resource chain by migrations `0010` and `0011`.
- Request identity is derived from the database Session Cookie and propagated through a server context.
- Project repositories and `require_project` enforce owner scope before document, chat, note, file or RAG operations.
- Chroma records include `user_id`; project queries inject `user_id + project_id + index_version` filters.
- Worker claims reject inconsistent Document/Job owner metadata.

## Known Migration Requirement

Existing Chroma vectors created before V2 do not contain `user_id`. Documents must be rebuilt before external deployment so all vectors use V2 metadata.

## Tests

- V2 cross-user project test: passed.
- Phase1-2 regression: 83 passed.
- Phase1-4 PostgreSQL/Worker/Chroma regression: 121 passed.

## Gate

Local testing allowed. External deployment remains blocked until existing vectors are rebuilt and cross-user document/file/vector tests run against real restored data.
