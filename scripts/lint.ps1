$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
& .\.venv-win\Scripts\python.exe -m ruff check apps tests scripts
Push-Location apps\web
try {
    npm run lint
}
finally {
    Pop-Location
}
