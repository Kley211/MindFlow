$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $env:MINDFLOW_REAL_DATA_COMMAND) {
    throw "MINDFLOW_REAL_DATA_COMMAND must point to the documented real-data E2E command."
}
Push-Location $root
try { Invoke-Expression $env:MINDFLOW_REAL_DATA_COMMAND } finally { Pop-Location }
