# V2 Phase 4 Private Deployment Design

## Configuration

- `deploy/Caddyfile` terminates HTTPS, routes Web/API and sets HSTS and security headers.
- `deploy/compose.private.yml` removes direct API, frontend and OCR host ports and exposes only Caddy 80/443.
- `.env.private.example` documents domain, explicit CORS origin, Secure Cookie and administrator bootstrap settings.

## Verification

Compose merge validation passed with a test domain. The normal local Compose remains loopback-only for development.

## External Gate

No real DNS, certificate issuance, internet port scan, phone/tablet network test, rollback or certificate failure drill was performed. Phase 4 is implemented as deployable configuration but remains unverified on a private server.
