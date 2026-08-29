# MindFlow

MindFlow V1 is a local, single-user knowledge-base assistant. Phase2 adds project-scoped PDF, Markdown, and TXT upload, document status queries, and secure content streaming on top of the Phase1 persistence layer.

## Prerequisites

- Windows PowerShell 7
- Python 3.12 available through `py -3.12`
- Node.js 22 and npm
- Docker Desktop with Linux containers

## Bootstrap

```powershell
.\scripts\bootstrap.ps1
Copy-Item .env.example .env
```

## Umi-OCR

Compose runs Umi-OCR v2.1.5 in headless mode and exposes it only on `127.0.0.1:1224`. The image is pinned by digest. Its public build recipe downloads the official Umi-OCR Linux release, and the image layers and runtime entrypoint were verified during Phase0.

- Compose URL: `http://umi-ocr:1224`
- Host smoke-test URL: `http://127.0.0.1:1224`
- Official protocol: `GET /api/ocr/get_options` and `POST /api/ocr`
- Official documentation: https://github.com/hiroi-sora/Umi-OCR/tree/main/docs/http
- Image build source: https://github.com/a15355447898a/umi-ocr-docker

PaddleOCR is an optional runtime fallback. Its adapter and fallback behavior are covered by contract tests. The Umi-OCR image itself uses the Paddle OCR engine, while the separate Python fallback package is not installed in the API image.

## Start

```powershell
docker compose --env-file .env -f deploy\compose.yml up --build
```

Compose runs the one-shot `migrate` service before starting the API and Worker. Uploaded binaries are stored in the shared `file_storage` volume under opaque, server-generated keys; physical paths are never an API identifier.

- Frontend: http://localhost:5173
- API liveness: http://localhost:8000/health
- API readiness: http://localhost:8000/ready
- Document API: `http://localhost:8000/api/v1/projects/{project_id}/documents`

`/health` reports API process liveness. `/ready` returns `200` only when PostgreSQL, Chroma, and the configured OCR provider are available. The Worker uses the same checks for its container health status.

## Checks

```powershell
.\scripts\test.ps1
.\scripts\lint.ps1
.\scripts\typecheck.ps1
.\scripts\compose-check.ps1
.\scripts\ci.ps1
```

Full Docker smoke test, including real OCR recognition:

```powershell
.\scripts\compose-smoke.ps1
```

Phase1 PostgreSQL and Linux filesystem tests run in an isolated Compose project:

```powershell
.\scripts\phase1-test.ps1
```

Phase2 upload, quota, transaction, API, and Phase1 regression tests run in a separate isolated Compose project:

```powershell
.\scripts\phase2-test.ps1
```

The Phase0 gate remains blocked if the Compose smoke test cannot pass.
