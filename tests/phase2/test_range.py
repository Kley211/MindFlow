import pytest

from apps.api.app.documents.errors import DocumentApiError
from apps.api.app.documents.service import ByteRange, parse_range_header


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        ("bytes=0-4", ByteRange(0, 4)),
        ("BYTES=0-4", ByteRange(0, 4)),
        ("bytes=5-", ByteRange(5, 9)),
        ("bytes=-3", ByteRange(7, 9)),
        ("bytes=0-99", ByteRange(0, 9)),
    ],
)
def test_parses_single_ranges(value: str | None, expected: ByteRange | None) -> None:
    assert parse_range_header(value, 10) == expected


@pytest.mark.parametrize(
    "value",
    [
        "items=0-1",
        "bytes=",
        "bytes=10-",
        "bytes=5-4",
        "bytes=+1-2",
        "bytes=0-+2",
        "bytes=0-1,3-4",
    ],
)
def test_rejects_unsatisfiable_ranges(value: str) -> None:
    with pytest.raises(DocumentApiError) as raised:
        parse_range_header(value, 10)
    assert raised.value.code == "RANGE_NOT_SATISFIABLE"
    assert raised.value.headers == {"Content-Range": "bytes */10"}
