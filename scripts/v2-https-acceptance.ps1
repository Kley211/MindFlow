param(
    [Parameter(Mandatory = $true)]
    [string]$Url,
    [string]$Output = "",
    [string]$LoginEmail = "",
    [string]$LoginPasswordEnv = "MINDFLOW_ACCEPTANCE_PASSWORD",
    [int]$MinimumCertificateDays = 14,
    [double]$TimeoutSeconds = 5
)

$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv-win\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw "Python environment not found: $python"
}
$resolvedOutput = if ($Output) {
    if ([System.IO.Path]::IsPathRooted($Output)) { $Output } else { Join-Path $root $Output }
} else {
    $timestamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
    Join-Path $root "artifacts\https-acceptance-$timestamp.json"
}

$arguments = @(
    "-m", "apps.api.app.ops.https_acceptance", $Url,
    "--output", $resolvedOutput,
    "--minimum-certificate-days", $MinimumCertificateDays,
    "--timeout", $TimeoutSeconds
)
if ($LoginEmail) {
    $arguments += @("--login-email", $LoginEmail, "--login-password-env", $LoginPasswordEnv)
}

Push-Location $root
try {
    & $python @arguments
    if ($LASTEXITCODE -ne 0) {
        throw "HTTPS acceptance failed. Evidence: $resolvedOutput"
    }
    Write-Output $resolvedOutput
} finally {
    Pop-Location
}
