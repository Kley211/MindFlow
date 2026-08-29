$ErrorActionPreference = "Stop"
& .\.venv-win\Scripts\python.exe -m ruff format apps tests scripts
