# MindFlow Architecture v1.0

## 1. MVP Boundary

MindFlow v1 is a local, single-user, Docker Compose application. It validates one loop:

```text
create project -> upload files -> build index -> ask with citations -> save note
```

Runtime components are a React/Vite UI, one FastAPI application, one local background worker, PostgreSQL, Chroma persistent storage, local file storage, and an OCR provider. There is no account system, public exposure, multi-user isolation, cloud sync, or scale-out requirement in v1.

## 2. Runtime Responsibilities

| Component | Responsibility |
|---|---|
| React/Vite | Project, upload, build status, chat, citation and note UI |
| FastAPI | Validation, use-case orchestration, chat API and secure file streaming |
| Background worker | Parse/OCR, chunk, batch embedding and Chroma writes |
| PostgreSQL | Business facts, job state, chat records, notes and cost telemetry |
| Chroma | Rebuildable vector index and minimal metadata |
| File storage | Original files addressed by opaque `file_key` |

The API returns `202 Accepted` after creating a `document_job`; OCR, embedding and indexing never run in the upload request. One worker is sufficient for the MVP. PostgreSQL is used for durable job state, but no lease protocol or distributed worker coordination is introduced.

## 3. Core Data Flow

### Upload

1. Accept a multipart stream into a temporary file with a hard byte limit.
2. Detect MIME and magic number, then validate PDF structure/page count (or text-file encoding/size).
3. Generate an opaque `file_key`; persist the file beneath the server-controlled storage root.
4. Insert `documents` and one `document_jobs` row in a transaction.
5. Return document/job IDs. The API never returns the physical path.

### Build

The single worker selects a pending job, marks it `Processing`, parses pages, runs the OCR provider when needed, writes chunks and embeddings in batches, then marks the job `Completed` or `Failed`. A failed job retains its error and can be explicitly rebuilt. Partial vector writes are cleaned or overwritten using deterministic chunk/vector IDs.

### Question

The API embeds the query, retrieves Chroma results filtered by `project_id`, verifies chunk/page IDs in PostgreSQL, applies a conservative evidence policy, builds bounded context, calls the LLM, validates citations, and stores the complete chat record and usage telemetry in one database transaction.

## 4. File Safety Model

`documents.file_key` is an opaque identifier, never a user path. A file-storage service maps it to a canonical path under one configured root. The mapping rejects absolute paths, `..` segments, alternate separators, symlinks escaping the root, and missing/incorrect ownership. File APIs accept only document IDs, verify project membership, and stream the resolved file; physical paths and storage roots are not exposed.

## 5. OCR Provider Strategy

- **Primary:** Umi-OCR.
- **Fallback:** PaddleOCR.

The provider interface returns page text, extraction method, and an error when recognition fails. Docker deployment with Umi-OCR must be validated in the first MVP phase; until that validation passes, the build is not considered release-ready. Fallback selection is configuration-driven and does not change the document or RAG contracts.

## 6. Explicitly Out of MVP Scope

The following are deliberately excluded: multi-tenancy and user accounts; event bus; workflow engine; Saga framework; multi-worker cluster; Redis/Celery/message queue; hybrid retrieval; cloud object storage; Agent runtime, Planner, Tool Runtime, Memory System, Observation Loop and Agent State Machine; model marketplace and per-user API keys; Kubernetes and public SaaS operations.

### V2 Evolution: Agent Capability

If real usage proves that multi-step learning workflows are needed, V2 may add a bounded Agent capability above the existing RAG application service. It may orchestrate approved read/write use cases with explicit budgets, confirmation for side effects, and the same project filtering, evidence and citation validation. The V2 design must be driven by measured workflows; no Agent runtime, planner, memory or state machine is part of v1.

## 7. MVP Acceptance Gates

- A real scanned-PDF sample can be deployed and indexed in the documented Docker environment.
- Duplicate submissions do not trigger an uncontrolled second build.
- A failed job can be manually rebuilt without corrupting prior successful data.
- File reads cannot escape the storage root.
- Every knowledge-base answer records model/prompt versions, token usage and estimated cost.
