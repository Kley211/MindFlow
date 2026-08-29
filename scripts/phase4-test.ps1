$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$projectName = "mindflow-phase4-test"
$compose = @("compose", "-p", $projectName, "-f", "deploy\compose.test.yml")
try {
    docker @compose build phase4-test phase4-real embedding-test
    docker @compose up -d postgres-test chroma-test embedding-test
    docker @compose run --rm phase4-test alembic upgrade head
    docker @compose run --rm phase4-test
    docker @compose run --rm phase4-real python scripts/phase4_smoke.py seed
    docker @compose restart chroma-test
    docker @compose run --rm phase4-real python scripts/phase4_smoke.py verify
}
finally {
    docker @compose down --volumes --remove-orphans
}
