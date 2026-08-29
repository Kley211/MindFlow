$ErrorActionPreference = "Stop"

py -3.12 -m venv .venv-win
& .\.venv-win\Scripts\python.exe -m pip install -r requirements-dev.txt
Push-Location apps\web
try {
    npm ci
}
finally {
    Pop-Location
}
