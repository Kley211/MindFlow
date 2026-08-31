# V2 Phase 7 Private Beta and Release Record

## Status

Not started. No friends were invited and no `v2.0.0` tag was created.

## Automated Baseline

- Basic API tests: 10 passed.
- V2 authentication/isolation tests: 4 passed.
- Phase1-2 regression: 83 passed.
- Phase1-4 Worker/Chroma regression: 121 passed.
- Phase5-7 unit tests: 15 passed.
- Backend Ruff and compile checks: passed.
- Frontend lint and production build: passed.
- Frontend desktop/tablet/mobile Playwright workflows: 3 passed.
- Private Compose configuration validation: passed with a test domain.

## Remaining Release Gates

- Close every V1.1 external release gate.
- Execute the historical vector ownership repair against the real deployment and archive its audit output.
- Complete real HTTPS multi-device and external exposure verification.
- Review endpoint rate-limit and model-call quota values against private-beta usage.
- Execute the two-user joint restore and failure drills against the real private deployment and archive the results.
- Run a 5-20 person invitation beta and review metrics.

Release decision: **blocked**.
