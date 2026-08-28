# MindFlow Database Design v1.0

PostgreSQL is the source of truth for business state. Chroma is rebuildable and must never be trusted for authorization or citation metadata. Original binaries remain outside PostgreSQL and are addressed only by `file_key`.

## 1. MVP ER Diagram

```mermaid
erDiagram
    DOCUMENTS ||--o{ CHUNKS : contains
    DOCUMENTS ||--o{ DOCUMENT_JOBS : builds
    CHAT_SESSIONS ||--o{ CHAT_MESSAGES : contains
    CHAT_MESSAGES ||--o{ NOTES : saved_as
```

`project_id` is a local application scope carried on documents, sessions and notes; a separate project table is not part of the compressed MVP persistence model.

## 2. Tables

### documents

`id`, `project_id`, `original_filename`, `mime_type`, `document_type`, `file_size_bytes`, `page_count`, `checksum`, `file_key`, `processing_status`, `created_at`, `updated_at`.

`file_key` is generated server-side. `processing_status` is `uploaded`, `processing`, `completed`, `partial`, `failed`, or `deleted`. Enforce per-project file, byte and page limits in the service and database transaction where practical.

### chunks

`id`, `document_id`, `page_number` (nullable for text files), `chunk_index`, `text`, `char_start`, `char_end`, `embedding_status`, `vector_id`, `embedding_model`, `index_version`, `created_at`.

Unique key: `(document_id, index_version, chunk_index)`. `vector_id` is deterministic. Chroma metadata contains `chunk_id`, `project_id`, `document_id`, page number and index version.

### document_jobs

`id`, `document_id`, `status`, `attempt_count`, `error_message`, `started_at`, `finished_at`, `created_at`, `updated_at`.

Allowed states only: `Pending`, `Processing`, `Completed`, `Failed`. A document may have one active job. Repeated submission with the same checksum for the same project reuses the existing completed document/index; a submission while a job is active returns the existing job. A different file revision creates a new document.

The worker processes one job at a time. It may retry transient provider/IO failures up to a small configured limit (default 2) with no lease or distributed coordination. Permanent validation failures go directly to `Failed`. Manual rebuild creates a new job for the same document after clearing/replacing the affected index version; it does not silently retry forever.

### chat_sessions

`id`, `project_id`, `title`, `created_at`, `updated_at`.

### chat_messages

`id`, `session_id`, `role`, `content`, `answer_mode`, `retrieval_status`, `citations_json`, `embedding_model`, `llm_model`, `prompt_version`, `prompt_tokens`, `completion_tokens`, `estimated_cost`, `created_at`.

`citations_json` is an immutable snapshot containing verified document ID, page number, chunk ID, filename snapshot and snippet. General-knowledge and refusal messages have no knowledge-base citations. Usage fields are nullable for failures and not-applicable messages.

### notes

`id`, `project_id`, `source_message_id`, `question`, `answer`, `citations_json`, `created_at`, `updated_at`.

Notes copy the citation snapshot so later document deletion does not rewrite history. A citation can be marked unavailable at read time; it must not become a path to deleted data.

## 3. Consistency and Indexing

- Upload commits database metadata only after temporary-file validation and successful move into the controlled root; orphan files are recorded for startup cleanup.
- Build writes chunks and vectors in idempotent batches. A chunk becomes `indexed` only after the corresponding Chroma write succeeds.
- Delete marks the document `deleted`, removes vectors by deterministic IDs, then removes the file. Each step is retryable and safe to repeat; no Saga framework or event bus is used.
- Queries always scope by `project_id` and verify returned IDs against PostgreSQL.
- Required indexes: `documents(project_id, created_at)`, `documents(project_id, checksum)`, `chunks(document_id, embedding_status)`, `document_jobs(status, created_at)`, `chat_sessions(project_id, updated_at)`, `chat_messages(session_id, created_at)`, and `notes(project_id, created_at)`.

## 4. Explicitly Out of MVP Scope

Task sub-tables, failure/event/audit tables, users and tenant tables, document-version graphs, event sourcing, workflow state storage, cloud object-storage metadata, and multi-worker coordination are out of MVP scope.
