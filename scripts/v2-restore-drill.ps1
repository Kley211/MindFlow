param(
    [Parameter(Mandatory = $true)]
    [string]$BackupPath,
    [string]$RestoreProject = "",
    [int]$RequireUsers = 2,
    [switch]$KeepRestored
)

$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path -Parent $PSScriptRoot
$archiveImage = "postgres:16-alpine@sha256:cf78e76683b9ca8c5733cbbdce6c9262b45b6767934dd0a95e671f9a0fc20685"
$previousChromaCollection = $env:CHROMA_COLLECTION

function Invoke-Docker([string[]]$Arguments) {
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "docker command failed with exit code $LASTEXITCODE"
    }
}

function Get-DockerOutput([string[]]$Arguments) {
    $output = & docker @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "docker command failed with exit code $LASTEXITCODE"
    }
    return ($output -join "`n").Trim()
}

if ($RequireUsers -lt 1) {
    throw "RequireUsers must be positive"
}

Push-Location $root
$restoreCreated = $false
try {
    $backup = (Resolve-Path -LiteralPath $BackupPath).Path
    $manifestPath = Join-Path $backup "manifest.json"
    if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
        throw "manifest.json is missing from the backup directory"
    }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    $env:CHROMA_COLLECTION = $manifest.source.chroma_collection
    if (-not $RestoreProject) {
        $RestoreProject = "mindflow-restore-" + (Get-Date).ToUniversalTime().ToString("yyyyMMddHHmmssfff")
    }
    if ($RestoreProject -notmatch "^mindflow-restore-[a-z0-9_-]+$") {
        throw "RestoreProject must use the mindflow-restore-* isolated prefix"
    }
    $compose = @("compose", "-p", $RestoreProject, "-f", "deploy\compose.restore.yml")
    Invoke-Docker ($compose + @("build", "verifier"))
    Invoke-Docker ($compose + @("create", "postgres", "chroma", "verifier"))
    $restoreCreated = $true
    $verifierContainer = Get-DockerOutput ($compose + @("ps", "-aq", "verifier"))
    $verifierImage = Get-DockerOutput @("inspect", "--format", "{{.Image}}", $verifierContainer)
    $verificationOutput = Get-DockerOutput @(
        "run", "--rm",
        "--mount", "type=bind,source=$backup,target=/backup,readonly",
        $verifierImage,
        "python", "-m", "apps.api.app.ops.backup_cli", "verify", "/backup/manifest.json"
    )
    $verificationOutput | ConvertFrom-Json | Out-Null
    $resultPath = Join-Path $backup "restore-result.json"
    $result = [ordered]@{
        backup_id = $manifest.backup_id
        restore_project = $RestoreProject
        checked_at = (Get-Date).ToUniversalTime().ToString("o")
        status = "running"
    }
    try {
        $config = Get-DockerOutput ($compose + @("config", "--format", "json")) | ConvertFrom-Json
        $postgresVolume = $config.volumes.postgres_data.name
        $chromaVolume = $config.volumes.chroma_data.name
        $fileVolume = $config.volumes.file_storage.name
        foreach ($volume in @($postgresVolume, $chromaVolume, $fileVolume)) {
            Invoke-Docker @("volume", "inspect", $volume) | Out-Null
        }
        Invoke-Docker @(
            "run", "--rm", "--entrypoint", "tar",
            "--mount", "type=bind,source=$backup,target=/backup,readonly",
            "--mount", "type=volume,source=$chromaVolume,target=/target",
            $archiveImage, "-xzf", "/backup/chroma.tar.gz", "-C", "/target"
        )
        Invoke-Docker @(
            "run", "--rm", "--entrypoint", "tar",
            "--mount", "type=bind,source=$backup,target=/backup,readonly",
            "--mount", "type=volume,source=$fileVolume,target=/target",
            $archiveImage, "-xzf", "/backup/file-storage.tar.gz", "-C", "/target"
        )
        Invoke-Docker ($compose + @("up", "-d", "--wait", "postgres"))
        $postgresContainer = Get-DockerOutput ($compose + @("ps", "-q", "postgres"))
        Invoke-Docker @("cp", (Join-Path $backup "postgres.dump"), "${postgresContainer}:/tmp/postgres.dump")
        Invoke-Docker ($compose + @(
            "exec", "-T", "postgres", "pg_restore", "-U", "mindflow", "-d", "mindflow",
            "--clean", "--if-exists", "--no-owner", "--no-privileges", "--exit-on-error",
            "/tmp/postgres.dump"
        ))
        Invoke-Docker ($compose + @("exec", "-T", "postgres", "rm", "-f", "/tmp/postgres.dump"))
        Invoke-Docker ($compose + @("up", "-d", "--wait", "chroma"))
        $restoreOutput = Get-DockerOutput ($compose + @(
            "run", "--rm", "verifier", "python", "-m", "apps.api.app.ops.restore_cli",
            "--expected-migration", $manifest.source.migration_version,
            "--require-users", $RequireUsers.ToString()
        ))
        $result.verification = $restoreOutput | ConvertFrom-Json
        $result.status = "passed"
        $result.checked_at = (Get-Date).ToUniversalTime().ToString("o")
        $result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $resultPath -Encoding UTF8
        Write-Output $resultPath
    } catch {
        $result.status = "failed"
        $result.checked_at = (Get-Date).ToUniversalTime().ToString("o")
        $result.message = $_.Exception.Message
        $result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $resultPath -Encoding UTF8
        throw
    }
} finally {
    if ($restoreCreated -and -not $KeepRestored) {
        Invoke-Docker ($compose + @("down", "--volumes", "--remove-orphans"))
    }
    $env:CHROMA_COLLECTION = $previousChromaCollection
    Pop-Location
}
