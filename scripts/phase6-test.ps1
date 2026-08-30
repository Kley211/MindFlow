$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$projectName = "mindflow-phase6-test"
$compose = @("compose", "-p", $projectName, "-f", "deploy\compose.test.yml")
try {
    docker @compose build phase4-test
    docker @compose up -d postgres-test chroma-test embedding-test
    docker @compose run --rm phase4-test alembic upgrade head
    docker @compose run --rm phase4-test alembic upgrade head
    docker @compose run --rm phase4-test python -m pytest -q tests/phase1 tests/phase2 tests/phase3 tests/phase4 tests/phase5 tests/phase6
    docker @compose run --rm phase4-test alembic downgrade -1
    docker @compose run --rm phase4-test alembic upgrade head
}
finally {
    docker @compose down --volumes --remove-orphans
}
