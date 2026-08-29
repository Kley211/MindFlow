import re
import unicodedata

from .extraction_models import ExtractionMethod, ExtractionUnit

_MULTIPLE_BLANK_LINES = re.compile(r"\n{3,}")


def clean_text(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in normalized.split("\n")]
    return _MULTIPLE_BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def build_ordered_units(
    values: list[tuple[int | None, str, ExtractionMethod]],
    *,
    keep_empty: bool = False,
) -> list[ExtractionUnit]:
    units: list[ExtractionUnit] = []
    cursor = 0
    for page_number, raw_text, method in values:
        text = clean_text(raw_text)
        if not text and not keep_empty:
            continue
        if units:
            cursor += 2
        start = cursor
        cursor += len(text)
        units.append(
            ExtractionUnit(
                unit_index=len(units),
                page_number=page_number,
                text=text,
                char_start=start,
                char_end=cursor,
                extraction_method=method,
            )
        )
    return units


def split_text_units(value: str) -> list[str]:
    cleaned = clean_text(value)
    if not cleaned:
        return []
    return [part for part in re.split(r"\n\s*\n", cleaned) if part]
