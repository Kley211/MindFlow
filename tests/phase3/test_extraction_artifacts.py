import uuid

import pytest

from apps.api.app.documents.extraction_artifacts import (
    serialize_artifact,
    write_artifact,
)
from apps.api.app.documents.extraction_models import (
    ExtractionArtifact,
    ExtractionSummary,
    ExtractionUnit,
)
from apps.api.app.documents.processing_errors import ProcessingError
from apps.api.app.storage import SecureFileStorage


def artifact() -> ExtractionArtifact:
    unit = ExtractionUnit(0, 1, "MindFlow", 0, 8, "native")
    return ExtractionArtifact(
        uuid.uuid4(),
        "a" * 64,
        [unit],
        ExtractionSummary(1, 1, 0, [], 8),
    )


def test_artifact_serialization_is_versioned_and_hides_storage_details() -> None:
    payload = serialize_artifact(artifact()).decode("utf-8")
    assert '"header":{"version":"phase3-extraction-v1"' in payload
    assert "file_key" not in payload


def test_artifact_rejects_invalid_character_range() -> None:
    value = artifact()
    invalid = ExtractionArtifact(
        value.document_id,
        value.source_checksum,
        [ExtractionUnit(0, 1, "MindFlow", 0, 7, "native")],
        value.summary,
    )
    with pytest.raises(ValueError, match="character range"):
        serialize_artifact(invalid)


def test_artifact_rejects_out_of_order_pages() -> None:
    document_id = uuid.uuid4()
    invalid = ExtractionArtifact(
        document_id,
        "b" * 64,
        [
            ExtractionUnit(0, 2, "Alpha", 0, 5, "native"),
            ExtractionUnit(1, 1, "Beta", 7, 11, "ocr"),
        ],
        ExtractionSummary(2, 2, 0, [], 9),
    )
    with pytest.raises(ValueError, match="page ordering"):
        serialize_artifact(invalid)


def test_invalid_artifact_is_permanent_not_retryable(tmp_path) -> None:
    value = artifact()
    invalid = ExtractionArtifact(
        value.document_id,
        value.source_checksum,
        [ExtractionUnit(0, 1, "MindFlow", 1, 9, "native")],
        value.summary,
    )
    with pytest.raises(ProcessingError) as caught:
        write_artifact(SecureFileStorage(tmp_path), invalid)
    assert caught.value.retryable is False
