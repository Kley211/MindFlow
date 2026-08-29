$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
& .\scripts\lint.ps1
& .\.venv-win\Scripts\python.exe -m ruff format --check apps tests scripts
& .\scripts\typecheck.ps1
& .\scripts\test.ps1
& .\scripts\compose-check.ps1
