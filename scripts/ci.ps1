$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
& .\scripts\lint.ps1
& .\.venv-win\Scripts\python.exe -m ruff format --check apps tests scripts
& .\scripts\typecheck.ps1
& .\scripts\test.ps1
Push-Location apps\web
try {
    npm test
    npm run test:e2e -- --list
    npm run build
}
finally {
    Pop-Location
}
& .\scripts\compose-check.ps1
