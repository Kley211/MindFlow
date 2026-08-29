$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$projectName = "mindflow-phase2-test"

try {
    docker compose -p $projectName -f deploy\compose.test.yml build phase2-test
    docker compose -p $projectName -f deploy\compose.test.yml up -d postgres-test
    docker compose -p $projectName -f deploy\compose.test.yml run --rm phase2-test alembic upgrade head
    docker compose -p $projectName -f deploy\compose.test.yml run --rm phase2-test
}
finally {
    docker compose -p $projectName -f deploy\compose.test.yml down --volumes --remove-orphans
}
