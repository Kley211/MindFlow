$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path -Parent $PSScriptRoot
$sourceProject = "mindflow-backup-test"
$restoreProject = "mindflow-restore-test"
$backupRoot = [System.IO.Path]::GetFullPath((Join-Path $root "artifacts\backup-restore-test"))
$allowedRoot = [System.IO.Path]::GetFullPath((Join-Path $root "artifacts")) + [System.IO.Path]::DirectorySeparatorChar
if (-not $backupRoot.StartsWith($allowedRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "backup restore test directory escaped the workspace artifacts directory"
}
$compose = @("compose", "-p", $sourceProject, "-f", "deploy\compose.backup-test.yml")

Push-Location $root
try {
    if (Test-Path -LiteralPath $backupRoot) {
        Remove-Item -LiteralPath $backupRoot -Recurse -Force
    }
    docker @compose build api worker
    docker @compose up -d --wait postgres chroma api worker
    docker @compose run --rm api alembic upgrade head
    docker @compose run --rm api python -m scripts.backup_restore_seed
    $manifest = & powershell -ExecutionPolicy Bypass -File scripts/v2-backup.ps1 `
        -ComposeProject $sourceProject `
        -BackupRoot $backupRoot `
        -ComposeFiles deploy/compose.backup-test.yml
    $backupPath = Split-Path -Parent ($manifest | Select-Object -Last 1)
    & powershell -ExecutionPolicy Bypass -File scripts/v2-restore-drill.ps1 `
        -BackupPath $backupPath `
        -RestoreProject $restoreProject `
        -RequireUsers 2
    $result = Get-Content -LiteralPath (Join-Path $backupPath "restore-result.json") -Raw | ConvertFrom-Json
    if ($result.status -ne "passed" -or $result.verification.users -lt 2 -or $result.verification.citations -ne 2) {
        throw "isolated restore verification result is incomplete"
    }
} finally {
    docker @compose down --volumes --remove-orphans
    docker compose -p $restoreProject -f deploy/compose.restore.yml down --volumes --remove-orphans
    if (Test-Path -LiteralPath $backupRoot) {
        Remove-Item -LiteralPath $backupRoot -Recurse -Force
    }
    Pop-Location
}
