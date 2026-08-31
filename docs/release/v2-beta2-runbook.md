# V2 Beta 2 Operations Runbook

## Historical Vector Ownership Repair

The repair uses PostgreSQL as the ownership authority and updates only the
`user_id` metadata of vectors belonging to the active index version. It does
not rerun OCR, chunking, or embedding.

Run an audit before making changes:

```powershell
docker compose -f deploy/compose.yml -f deploy/compose.private.yml run --rm api python -m apps.api.app.indexing.ownership_cli --dry-run
```

The command prints a JSON result. `scanned` is the number of active vectors and
`repaired` is the number that require an ownership update. A missing active
vector stops the command instead of silently accepting PostgreSQL/Chroma drift.

Apply and verify the repair:

```powershell
docker compose -f deploy/compose.yml -f deploy/compose.private.yml run --rm api python -m apps.api.app.indexing.ownership_cli
docker compose -f deploy/compose.yml -f deploy/compose.private.yml run --rm api python -m apps.api.app.indexing.ownership_cli --dry-run
```

The final dry run must report `repaired` as `0`. Keep the three JSON outputs as
release evidence. Back up PostgreSQL, Chroma, and file storage before running
the write command against a real deployment.

## Joint Backup

The backup command requires the PostgreSQL, Chroma, API, and Worker services to
be running. Pass the same Compose project and Compose files used by the private
deployment so service restart behavior does not change.

```powershell
.\scripts\v2-backup.ps1 `
  -ComposeProject mindflow `
  -ComposeFiles @("deploy\compose.yml", "deploy\compose.private.yml")
```

The command enters a maintenance window, creates `postgres.dump`,
`chroma.tar.gz`, `file-storage.tar.gz`, and a checksummed `manifest.json`, then
restores the stopped services. A failed backup does not create a completed
manifest.

## Isolated Restore Drill

Restore a backup into a newly named Compose project. The source deployment is
not modified.

```powershell
.\scripts\v2-restore-drill.ps1 `
  -BackupPath artifacts\backups\<backup-id> `
  -RequireUsers 2
```

The drill validates the manifest before extraction, restores three new volumes,
and checks migration version, owner chains, source checksums, extraction
artifacts, active vector metadata, and Citation provenance. It writes
`restore-result.json` beside the manifest and removes the isolated containers
and volumes unless `-KeepRestored` is supplied.

For the Phase 7 gate, set `MINDFLOW_COMPOSE_FILES` to a semicolon-separated
list, for example `deploy\compose.yml;deploy\compose.private.yml`.

## Public HTTPS Acceptance

Run this command from a network outside the server. It verifies the public TLS
certificate and remaining lifetime, HTTP-to-HTTPS redirect, frontend and API
health endpoints, security headers, and that the internal service ports 5173,
8000, 1224, and 5432 cannot be reached from the probe host.

```powershell
.\scripts\v2-https-acceptance.ps1 `
  -Url https://mindflow.example.com
```

To also verify a real authenticated session, put the password in an environment
variable so it is not exposed in process arguments or the JSON evidence:

```powershell
$env:MINDFLOW_ACCEPTANCE_PASSWORD = "<password>"
.\scripts\v2-https-acceptance.ps1 `
  -Url https://mindflow.example.com `
  -LoginEmail admin@example.com
Remove-Item Env:MINDFLOW_ACCEPTANCE_PASSWORD
```

The authenticated check requires both cookies to be `Secure` with an accepted
`SameSite` value, requires the session cookie to be `HttpOnly`, and requires the
CSRF cookie to remain readable by the web application. It also calls `/me` and
logs the test session out. The evidence contains attributes only, never cookie
values or the password.

Keep the generated `artifacts/https-acceptance-*.json` with the release record.
A passing script is not evidence of real device compatibility: complete a
manual sign-in, document upload/read, chat citation, refresh, and sign-out flow
on one physical phone and one physical tablet before opening the beta.
