$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
docker compose --env-file .env.example -f deploy\compose.yml config --quiet
