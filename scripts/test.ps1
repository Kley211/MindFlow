$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
& .\.venv-win\Scripts\python.exe -m pytest -q
Push-Location apps\web
try {
    npm test
}
finally {
    Pop-Location
}
