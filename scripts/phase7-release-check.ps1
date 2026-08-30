$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$results = [ordered]@{}

function Invoke-Gate([string]$Name, [scriptblock]$Action) {
    $started = Get-Date
    try {
        & $Action
        if (-not $?) { throw "$Name returned a failed status." }
        if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) { throw "$Name exited with code $LASTEXITCODE." }
        $results[$Name] = @{ status = "passed"; duration_seconds = ((Get-Date) - $started).TotalSeconds }
    } catch {
        $results[$Name] = @{ status = "failed"; duration_seconds = ((Get-Date) - $started).TotalSeconds; message = $_.Exception.Message }
        throw
    }
}

try {
    Push-Location $root
    foreach ($required in @("MINDFLOW_REAL_DATA_COMMAND", "MINDFLOW_FAULT_COMMAND", "MINDFLOW_DATABASE_URL", "MINDFLOW_STORAGE_ROOT", "MINDFLOW_CHROMA_ARCHIVE")) {
        if (-not (Get-Item "Env:$required" -ErrorAction SilentlyContinue)) {
            throw "$required is required before the release gate can run."
        }
    }
    Invoke-Gate "compose_check" { & powershell -ExecutionPolicy Bypass -File .\scripts\compose-check.ps1 }
    Invoke-Gate "phase6_regression" { & powershell -ExecutionPolicy Bypass -File .\scripts\phase6-test.ps1 }
    Invoke-Gate "real_data_e2e" { & powershell -ExecutionPolicy Bypass -File .\scripts\phase7-e2e.ps1 }
    Invoke-Gate "fault_drills" { & powershell -ExecutionPolicy Bypass -File .\scripts\phase7-faults.ps1 }
    Invoke-Gate "backup_restore" { & powershell -ExecutionPolicy Bypass -File .\scripts\phase7-backup-restore.ps1 }
    $results["release"] = @{ status = "passed"; checked_at = (Get-Date).ToUniversalTime().ToString("o") }
} catch {
    $results["release"] = @{ status = "blocked"; checked_at = (Get-Date).ToUniversalTime().ToString("o") }
    throw
} finally {
    Pop-Location
    $output = Join-Path $root "docs\release\phase7-release-result.json"
    New-Item -ItemType Directory -Force (Split-Path $output) | Out-Null
    $results | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 $output
}
