$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$projectName = "mindflow-phase1-test"

try {
    docker compose -p $projectName -f deploy\compose.test.yml build
    docker compose -p $projectName -f deploy\compose.test.yml up -d postgres-test
    docker compose -p $projectName -f deploy\compose.test.yml run --rm phase1-test alembic upgrade head
    docker compose -p $projectName -f deploy\compose.test.yml run --rm phase1-test python -m scripts.phase1_persistence_probe seed
    docker compose -p $projectName -f deploy\compose.test.yml restart postgres-test
    docker compose -p $projectName -f deploy\compose.test.yml run --rm phase1-test python -m scripts.phase1_persistence_probe verify
    docker compose -p $projectName -f deploy\compose.test.yml run --rm phase1-test
}
finally {
    docker compose -p $projectName -f deploy\compose.test.yml down --volumes --remove-orphans
}
