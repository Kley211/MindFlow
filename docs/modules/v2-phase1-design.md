# V2 Phase 1 Authentication Design

## Requirements and Interfaces

- Invitation-only registration; no public registration.
- Argon2id password hashing with a minimum password policy.
- Random database-backed sessions; only hashed session and CSRF tokens are persisted.
- `HttpOnly` session cookie plus double-submit CSRF token.
- Login, logout, current user, password change, invitation creation and account status APIs.
- Persistent login failure count and 15-minute lockout after five failures.

Primary endpoints are `/api/v1/auth/*` and `/api/v1/admin/*`. Client requests never accept a user ID as resource ownership input.

## Data and Migration

Migrations `0009` and `0012` add users, invitations, sessions, security events and account lockout state. The fixed initial administrator ID is used only to preserve historical ownership; application startup replaces the bootstrap password hash with the configured Argon2id hash.

## Tests

`docker compose -p mindflow-v2-test -f deploy/compose.test.yml up --build --abort-on-container-exit --exit-code-from v2-test v2-test`

Result: 4 passed. Coverage includes Cookie flags, CSRF rejection, invitation replay, password session revocation, project isolation and lockout.

## Review

Passwords and raw session tokens are not logged or persisted. Production must replace the development administrator password and enable Secure cookies.
