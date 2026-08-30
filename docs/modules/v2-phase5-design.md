# V2 Phase 5 Quota, Admin and Audit Design

## Implemented

- Per-user project, file, byte and page limits.
- Existing per-project file, byte and page limits retained.
- Checks execute before file publication and Job creation.
- Persistent account lockout after repeated login failures.
- Minimal administrator invitation, user listing and enable/disable APIs and UI.
- Session revocation on account disable.
- Security events for login, logout, invitation, password and user status operations.

## Partial Items

Question, upload and file-stream short-window rate limits and model-call quotas are not yet implemented. Admin health, failed-job, storage and backup result summaries remain server/operator functions rather than complete UI panels.

## Tests

V2 auth/admin security suite: 4 passed. Existing upload quota and API regressions are included in the 83 and 121 test runs.

## Gate

Not ready for friend beta until remaining endpoint rate limits and model-call accounting are implemented and tested.
