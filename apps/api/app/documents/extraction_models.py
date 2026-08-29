import uuid
from dataclasses import asdict, dataclass
from typing import Any, Literal

EXTRACTION_VERSION = "phase3-extraction-v1"
ExtractionMethod = Literal["native", "ocr", "text"]


@dataclass(frozen=True)
class ExtractionUnit:
    unit_index: int
    page_number: int | None
    text: str
    char_start: int
    char_end: int
    extraction_method: ExtractionMethod

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExtractionSummary:
    total_units: int
    succeeded_units: int
    failed_units: int
    failed_pages: list[int]
    character_count: int

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExtractionArtifact:
    document_id: uuid.UUID
    source_checksum: str
    units: list[ExtractionUnit]
    summary: ExtractionSummary
    version: str = EXTRACTION_VERSION

    def as_dict(self) -> dict[str, Any]:
        return {
            "header": {
                "version": self.version,
                "document_id": str(self.document_id),
                "source_checksum": self.source_checksum,
            },
            "units": [unit.as_dict() for unit in self.units],
            "summary": self.summary.as_dict(),
        }


@dataclass(frozen=True)
class ExtractionResult:
    units: list[ExtractionUnit]
    failed_pages: list[int]

    @property
    def total_units(self) -> int:
        return len(self.units) + len(self.failed_pages)

    @property
    def succeeded_units(self) -> int:
        return len(self.units)

    @property
    def summary(self) -> ExtractionSummary:
        return ExtractionSummary(
            total_units=self.total_units,
            succeeded_units=self.succeeded_units,
            failed_units=len(self.failed_pages),
            failed_pages=list(self.failed_pages),
            character_count=sum(len(unit.text) for unit in self.units),
        )
