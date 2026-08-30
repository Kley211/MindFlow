$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$backupRoot = if ($env:MINDFLOW_BACKUP_ROOT) { $env:MINDFLOW_BACKUP_ROOT } else { Join-Path $root "artifacts\backups" }
New-Item -ItemType Directory -Force $backupRoot | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$target = Join-Path $backupRoot $stamp
New-Item -ItemType Directory -Force $target | Out-Null
$databaseDump = Join-Path $target "postgres.sql"
$filesArchive = Join-Path $target "file-storage.zip"
if (-not $env:MINDFLOW_DATABASE_URL -or -not $env:MINDFLOW_STORAGE_ROOT) {
    throw "MINDFLOW_DATABASE_URL and MINDFLOW_STORAGE_ROOT are required for a real backup."
}
if (-not $env:MINDFLOW_CHROMA_ARCHIVE -or -not (Test-Path -LiteralPath $env:MINDFLOW_CHROMA_ARCHIVE)) {
    throw "MINDFLOW_CHROMA_ARCHIVE must point to an existing Chroma archive."
}
& pg_dump $env:MINDFLOW_DATABASE_URL --no-owner --no-privileges --file $databaseDump
Compress-Archive -Path (Join-Path $env:MINDFLOW_STORAGE_ROOT "*") -DestinationPath $filesArchive -Force
$manifest = [ordered]@{
    backup_id = $stamp
    created_at = (Get-Date).ToUniversalTime().ToString("o")
    components = @("postgres", "chroma", "file_storage")
    status = "completed"
    artifacts = @("postgres.sql", "file-storage.zip")
    chroma = "chroma archive supplied"
}
$manifest | ConvertTo-Json -Depth 5 | Set-Content -Encoding UTF8 (Join-Path $target "manifest.json")
Write-Output (Join-Path $target "manifest.json")
