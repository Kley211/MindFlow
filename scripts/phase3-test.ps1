$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true
$projectName = "mindflow-phase3-test"

try {
    docker compose -p $projectName -f deploy\compose.test.yml build phase3-test phase3-real embedding-test
    docker compose -p $projectName -f deploy\compose.test.yml up -d postgres-test umi-ocr-test chroma-test embedding-test
    docker compose -p $projectName -f deploy\compose.test.yml run --rm phase3-test alembic upgrade head
    docker compose -p $projectName -f deploy\compose.test.yml run --rm phase3-test
    docker compose -p $projectName -f deploy\compose.test.yml run --rm phase3-real
}
finally {
    docker compose -p $projectName -f deploy\compose.test.yml down --volumes --remove-orphans
}
