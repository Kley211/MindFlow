# V2 Phase 5 Quota, Admin and Audit Design

## Implemented

- Per-user project, file, byte and page limits.
- Existing per-project file, byte and page limits retained.
- Checks execute before file publication and Job creation.
- Persistent account lockout after repeated login failures.
- Minimal administrator invitation, user listing and enable/disable APIs and UI.
- Session revocation on account disable.
- Security events for login, logout, invitation, password and user status operations.

## Implemented In Beta Readiness Iteration

- Login, upload, question and file-stream short-window limits use an in-process sliding window keyed by account (or client plus email for login).
- Rate-limit responses use HTTP 429, a stable error code and `Retry-After`.
- Daily model-call quotas are reserved atomically in PostgreSQL before calling the provider.
- Failed provider calls release their reservation; successful calls persist actual prompt and completion token totals.
- A zero request limit or model daily-call limit disables that specific control for local development.

## Remaining Partial Items

Admin health, failed-job, storage and backup result summaries remain server/operator functions rather than complete UI panels. The in-process request limiter is intentionally single-instance; a future multi-instance deployment requires a new ADR and shared limiter.

## Tests

V2 auth/admin security suite: 4 passed. Existing upload quota and API regressions are included in the 83 and 121 test runs.

## Gate

Endpoint limits and model-call accounting are implemented. Friend beta remains blocked by the real HTTPS, historical vector rebuild and isolated restore gates.
