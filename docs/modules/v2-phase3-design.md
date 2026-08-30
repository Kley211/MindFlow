# V2 Phase 3 Frontend Authentication Design

## Incremental UI Changes

The existing purple knowledge-card UI was not redesigned. Added surfaces are limited to:

- Login and invitation redemption gate.
- Session-expired notice.
- Current account and logout icon in the existing sidebar footer.
- Administrator-only shield icon and compact user/invitation modal.

All API calls use same-origin credentials and automatically attach the CSRF header for unsafe methods. Vite proxies `/api`, `/health` and `/ready` to avoid localhost/127.0.0.1 cookie-site mismatches. A 401 clears the prior project selection and returns to login.

## Tests

`npm run lint` and `npm run build`: passed. Playwright desktop, tablet and mobile mock-API workflows: 3 passed.

Real network multi-device and real Session-expiry evidence is still required before external deployment.
