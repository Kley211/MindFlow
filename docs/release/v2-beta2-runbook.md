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
