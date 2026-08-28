# MindFlow Security v1.0

## 1. Deployment Boundary

V1 is local and single-user. Bind services to loopback by default; do not expose FastAPI, PostgreSQL, Chroma or file storage to a LAN or the public internet without adding authentication, authorization and TLS. “No login” is a deployment constraint, not a security feature.

## 2. Secure File Model

The database stores only an opaque `file_key`. Users and clients can submit document IDs, never filesystem paths. A server-side storage service resolves `file_key` beneath one canonical root and rejects absolute paths, `..`, alternate separators, symlinks leaving the root, and keys containing control characters. The API verifies that the document belongs to the requested project before streaming it and never returns the resolved path.

## 3. Upload Validation Flow

1. Enforce request and per-file byte limits while streaming to a temporary file.
2. Enforce per-project total bytes, file count and PDF page-count limits.
3. Detect MIME from content, not only the filename or client header.
4. Check magic numbers: PDF must begin with a valid `%PDF-` header; text formats must pass the configured encoding and content checks.
5. Parse and validate PDF structure, reject malformed/encrypted/unsupported PDFs according to policy, and cap decompressed/temporary output size.
6. Compute checksum, generate `file_key`, move only validated content into the storage root, and create database rows.
7. Run parsing/OCR in a restricted worker process with timeouts; delete temporary artifacts on success or failure.

Initial limits are 100 MB per file, 1 GB per project and 2,000 PDF pages per project. These are hard safety limits and must be configurable downward.

## 4. Content and Provider Risks

Uploaded documents and OCR text are untrusted data and may contain prompt-injection instructions. They are placed in a data-only context and cannot change system policy, project filters or tool permissions. External LLM/embedding providers receive only the minimum required content; provider retention/training settings and API-key handling must be documented before any non-local deployment.

## 5. API and Runtime Controls

Validate IDs and enum values server-side, cap request body and question length, configure strict CORS for the local UI, avoid detailed provider errors in responses, and redact keys, tokens and document contents from logs. Run containers with least privilege, narrow volume mounts and no host Docker socket. Add health checks for PostgreSQL, Chroma, the worker and OCR provider.

## 6. Deletion, Backup and Recovery

Document deletion is idempotent: mark deleted, remove deterministic vectors, then remove the file; repeat failures safely. Deleted files must not be served through historical citations. Local backups must cover PostgreSQL, Chroma and the file root together; restore order and a periodic restore test are required before treating the data as recoverable.

## 7. Explicitly Out of MVP Scope

Public multi-tenant authentication, RBAC, SSO, per-user API keys, WAF, enterprise audit pipelines, cloud KMS/object storage, cross-region disaster recovery, event bus and formal compliance controls are out of MVP scope.
