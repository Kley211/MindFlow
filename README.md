# MindFlow

## Phase0 baseline

Copy `.env.example` to `.env`, then run `docker compose --env-file .env -f deploy/compose.yml up --build`.

API: http://localhost:8000/health

Frontend: http://localhost:5173

Local Python checks: `python -m pytest`, `ruff check .`, `mypy apps`.

