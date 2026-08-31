param(
    [string]$ComposeProject = "mindflow",
    [string]$BackupRoot = "",
    [string[]]$ComposeFiles = @("deploy\compose.yml")
)

$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path -Parent $PSScriptRoot
$archiveImage = "postgres:16-alpine@sha256:cf78e76683b9ca8c5733cbbdce6c9262b45b6767934dd0a95e671f9a0fc20685"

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

Push-Location $root
try {
    $compose = @("compose", "-p", $ComposeProject)
    foreach ($file in $ComposeFiles) {
        $compose += @("-f", $file)
    }
    $running = (Get-DockerOutput ($compose + @("ps", "--status", "running", "--services"))) -split "`n"
    foreach ($service in @("postgres", "chroma", "api", "worker")) {
        if ($running -notcontains $service) {
            throw "required service is not running: $service"
        }
    }

    $config = Get-DockerOutput ($compose + @("config", "--format", "json")) | ConvertFrom-Json
    $chromaVolume = $config.volumes.chroma_data.name
    $fileVolume = $config.volumes.file_storage.name
    foreach ($volume in @($chromaVolume, $fileVolume)) {
        Invoke-Docker @("volume", "inspect", $volume) | Out-Null
    }

    $runtime = Get-DockerOutput ($compose + @(
        "exec", "-T", "api", "python", "-m", "apps.api.app.ops.backup_cli", "runtime"
    )) | ConvertFrom-Json
    $apiContainer = Get-DockerOutput ($compose + @("ps", "-q", "api"))
    $apiImage = Get-DockerOutput @("inspect", "--format", "{{.Image}}", $apiContainer)
    $gitCommit = (& git rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $gitCommit) {
        throw "git commit could not be resolved"
    }

    $resolvedBackupRoot = if ($BackupRoot) {
        $candidate = if ([System.IO.Path]::IsPathRooted($BackupRoot)) {
            $BackupRoot
        } else {
            Join-Path $root $BackupRoot
        }
        [System.IO.Path]::GetFullPath($candidate)
    } else {
        Join-Path $root "artifacts\backups"
    }
    New-Item -ItemType Directory -Force $resolvedBackupRoot | Out-Null
    $backupId = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssfffZ")
    $target = Join-Path $resolvedBackupRoot $backupId
    New-Item -ItemType Directory $target | Out-Null
    $target = (Resolve-Path -LiteralPath $target).Path
    $maintenanceStarted = $false
    try {
        $maintenanceStarted = $true
        Invoke-Docker ($compose + @("stop", "api", "worker"))
        Invoke-Docker ($compose + @(
            "exec", "-T", "postgres", "pg_dump", "-U", "mindflow", "-d", "mindflow",
            "--format=custom", "--no-owner", "--no-privileges", "--file", "/tmp/mindflow-backup.dump"
        ))
        $postgresContainer = Get-DockerOutput ($compose + @("ps", "-q", "postgres"))
        Invoke-Docker @("cp", "${postgresContainer}:/tmp/mindflow-backup.dump", (Join-Path $target "postgres.dump"))
        Invoke-Docker ($compose + @("exec", "-T", "postgres", "rm", "-f", "/tmp/mindflow-backup.dump"))
        Invoke-Docker ($compose + @("stop", "chroma"))
        Invoke-Docker @(
            "run", "--rm", "--entrypoint", "tar",
            "--mount", "type=volume,source=$chromaVolume,target=/source,readonly",
            "--mount", "type=bind,source=$target,target=/backup",
            $archiveImage, "-czf", "/backup/chroma.tar.gz", "-C", "/source", "."
        )
        Invoke-Docker @(
            "run", "--rm", "--entrypoint", "tar",
            "--mount", "type=volume,source=$fileVolume,target=/source,readonly",
            "--mount", "type=bind,source=$target,target=/backup",
            $archiveImage, "-czf", "/backup/file-storage.tar.gz", "-C", "/source", "."
        )
    } finally {
        if ($maintenanceStarted) {
            Invoke-Docker ($compose + @("up", "-d", "chroma", "api", "worker"))
        }
    }

    Invoke-Docker @(
        "run", "--rm",
        "--mount", "type=bind,source=$target,target=/backup",
        $apiImage,
        "python", "-m", "apps.api.app.ops.backup_cli", "create", "/backup",
        "--backup-id", $backupId,
        "--app-version", $runtime.app_version,
        "--api-image", $apiImage,
        "--migration-version", $runtime.migration_version,
        "--index-version", $runtime.index_version,
        "--chroma-collection", $runtime.chroma_collection,
        "--git-commit", $gitCommit,
        "--compose-project", $ComposeProject
    )
    Write-Output (Join-Path $target "manifest.json")
} finally {
    Pop-Location
}
