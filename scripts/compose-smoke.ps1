$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$compose = @("compose", "--env-file", ".env.example", "-f", "deploy\compose.yml")
docker @compose up --build -d
try {
    $deadline = (Get-Date).AddMinutes(5)
    $passed = $false
    do {
        $health = docker @compose ps --format json | ConvertFrom-Json
        $unhealthy = @($health | Where-Object { $_.Health -eq "unhealthy" })
        if ($unhealthy.Count -gt 0) {
            throw "A Compose service became unhealthy."
        }
        $migration = @($health | Where-Object { $_.Service -eq "migrate" })
        if ($migration.Count -eq 1 -and $migration[0].State -eq "exited" -and $migration[0].ExitCode -ne 0) {
            throw "Database migration failed."
        }
        $runtime = @($health | Where-Object { $_.Service -ne "migrate" })
        $pending = @($runtime | Where-Object { $_.State -ne "running" -or ($_.Health -and $_.Health -ne "healthy") })
        if ($pending.Count -eq 0 -and $runtime.Count -ge 6) {
            try {
                & .\.venv-win\Scripts\python.exe -m scripts.ocr_smoke --url http://127.0.0.1:1224
                Invoke-RestMethod http://127.0.0.1:8000/ready | Out-Null
                Write-Host "Compose smoke test passed."
                $passed = $true
                break
            }
            catch {
                Write-Host "Services are healthy; waiting for host endpoints to settle."
            }
        }
        Start-Sleep -Seconds 3
    } while ((Get-Date) -lt $deadline)
    if (-not $passed) {
        throw "Timed out waiting for Compose services."
    }
}
finally {
    docker @compose down
}
