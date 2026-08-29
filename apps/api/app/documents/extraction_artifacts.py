import json
import re
import uuid
from io import BytesIO

from ..storage import SecureFileStorage, StoredFile
from .extraction_models import EXTRACTION_VERSION, ExtractionArtifact
from .processing_errors import ProcessingError, ProcessingErrorCode


def serialize_artifact(artifact: ExtractionArtifact) -> bytes:
    validate_artifact(artifact)
    return json.dumps(
        artifact.as_dict(), ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")


def validate_artifact(artifact: ExtractionArtifact) -> None:
    if artifact.version != EXTRACTION_VERSION:
        raise ValueError("unsupported extraction artifact version")
    if re.fullmatch(r"[0-9a-f]{64}", artifact.source_checksum) is None:
        raise ValueError("invalid source checksum")
    previous_end = -2
    page_numbers: list[int] = []
    for index, unit in enumerate(artifact.units):
        expected_start = 0 if index == 0 else previous_end + 2
        if unit.unit_index != index or unit.char_start != expected_start:
            raise ValueError("invalid extraction unit ordering")
        if unit.char_end != unit.char_start + len(unit.text):
            raise ValueError("invalid extraction character range")
        previous_end = unit.char_end
        if unit.page_number is None:
            if unit.extraction_method != "text":
                raise ValueError("invalid extraction provenance")
        else:
            if unit.page_number < 1 or unit.extraction_method not in {"native", "ocr"}:
                raise ValueError("invalid extraction provenance")
            page_numbers.append(unit.page_number)
    if page_numbers and (
        len(page_numbers) != len(artifact.units)
        or page_numbers != sorted(set(page_numbers))
    ):
        raise ValueError("invalid extraction page ordering")
    if artifact.summary.succeeded_units != len(artifact.units):
        raise ValueError("invalid extraction summary")
    if (
        artifact.summary.total_units
        != len(artifact.units) + artifact.summary.failed_units
    ):
        raise ValueError("invalid extraction unit count")
    failed_pages = artifact.summary.failed_pages
    if (
        failed_pages != sorted(set(failed_pages))
        or any(page < 1 for page in failed_pages)
        or set(failed_pages) & set(page_numbers)
        or artifact.summary.failed_units != len(failed_pages)
        or artifact.summary.character_count
        != sum(len(unit.text) for unit in artifact.units)
    ):
        raise ValueError("invalid extraction summary")


def write_artifact(
    storage: SecureFileStorage, artifact: ExtractionArtifact
) -> StoredFile:
    try:
        serialized = serialize_artifact(artifact)
    except (TypeError, ValueError) as exc:
        raise ProcessingError(
            ProcessingErrorCode.EXTRACTION_ARTIFACT_WRITE_FAILED,
            "The extraction result is invalid.",
            retryable=False,
        ) from exc
    try:
        return storage.write(BytesIO(serialized))
    except Exception as exc:
        raise ProcessingError(
            ProcessingErrorCode.EXTRACTION_ARTIFACT_WRITE_FAILED,
            "The extraction result could not be stored.",
            retryable=True,
        ) from exc


def load_artifact(
    storage: SecureFileStorage,
    file_key: str,
    *,
    document_id: uuid.UUID,
    source_checksum: str,
) -> dict[str, object]:
    with storage.open(file_key) as source:
        payload = json.load(source)
    if not isinstance(payload, dict):
        raise TypeError("artifact must be an object")
    header = payload.get("header")
    if not isinstance(header, dict):
        raise TypeError("artifact header is invalid")
    if (
        header.get("version") != EXTRACTION_VERSION
        or header.get("document_id") != str(document_id)
        or header.get("source_checksum") != source_checksum
    ):
        raise ValueError("artifact identity mismatch")
    units = payload.get("units")
    summary = payload.get("summary")
    if not isinstance(units, list) or not isinstance(summary, dict):
        raise TypeError("artifact body is invalid")
    previous_end = -2
    page_numbers: list[int] = []
    for index, unit in enumerate(units):
        if not isinstance(unit, dict):
            raise TypeError("artifact unit is invalid")
        text = unit.get("text")
        start = unit.get("char_start")
        end = unit.get("char_end")
        page_number = unit.get("page_number")
        method = unit.get("extraction_method")
        expected_start = 0 if index == 0 else previous_end + 2
        if (
            unit.get("unit_index") != index
            or not isinstance(text, str)
            or not isinstance(start, int)
            or not isinstance(end, int)
            or start != expected_start
            or end != start + len(text)
        ):
            raise ValueError("artifact unit ordering is invalid")
        if page_number is None:
            if method != "text":
                raise ValueError("artifact provenance is invalid")
        elif (
            not isinstance(page_number, int)
            or page_number < 1
            or method not in {"native", "ocr"}
        ):
            raise ValueError("artifact provenance is invalid")
        else:
            page_numbers.append(page_number)
        previous_end = end
    if page_numbers and (
        len(page_numbers) != len(units) or page_numbers != sorted(set(page_numbers))
    ):
        raise ValueError("artifact page ordering is invalid")
    failed_pages = summary.get("failed_pages")
    total_units = summary.get("total_units")
    succeeded_units = summary.get("succeeded_units")
    failed_units = summary.get("failed_units")
    if (
        not isinstance(total_units, int)
        or not isinstance(succeeded_units, int)
        or not isinstance(failed_units, int)
        or total_units != len(units) + failed_units
        or succeeded_units != len(units)
        or not isinstance(failed_pages, list)
        or any(not isinstance(page, int) or page < 1 for page in failed_pages)
        or failed_units != len(failed_pages)
        or failed_pages != sorted(set(failed_pages))
        or set(failed_pages) & set(page_numbers)
        or summary.get("character_count") != sum(len(unit["text"]) for unit in units)
    ):
        raise ValueError("artifact summary is invalid")
    return payload
