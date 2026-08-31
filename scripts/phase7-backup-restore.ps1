$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$composeProject = if ($env:MINDFLOW_COMPOSE_PROJECT) {
    $env:MINDFLOW_COMPOSE_PROJECT
} else {
    "mindflow"
}
$backupRoot = if ($env:MINDFLOW_BACKUP_ROOT) {
    $env:MINDFLOW_BACKUP_ROOT
} else {
    Join-Path $root "artifacts\backups"
}
$composeFiles = if ($env:MINDFLOW_COMPOSE_FILES) {
    @($env:MINDFLOW_COMPOSE_FILES -split ";" | Where-Object { $_ })
} else {
    @("deploy\compose.yml")
}
$requireUsers = if ($env:MINDFLOW_REQUIRE_RESTORE_USERS) {
    [int]$env:MINDFLOW_REQUIRE_RESTORE_USERS
} else {
    2
}

Push-Location $root
try {
    $backupOutput = & .\scripts\v2-backup.ps1 `
        -ComposeProject $composeProject `
        -BackupRoot $backupRoot `
        -ComposeFiles $composeFiles
    $manifestPath = $backupOutput | Select-Object -Last 1
    $backupPath = Split-Path -Parent $manifestPath
    & .\scripts\v2-restore-drill.ps1 `
        -BackupPath $backupPath `
        -RequireUsers $requireUsers
} finally {
    Pop-Location
}
