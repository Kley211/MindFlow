$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
& .\.venv-win\Scripts\python.exe -m mypy --explicit-package-bases apps
Push-Location apps\web
try {
    npm run build
}
finally {
    Pop-Location
}
