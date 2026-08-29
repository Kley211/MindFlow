from pathlib import Path

import pytest
from starlette.requests import Request

from apps.api.app.documents.errors import DocumentApiError
from apps.api.app.documents.multipart import (
    MAX_MULTIPART_OVERHEAD_BYTES,
    MultipartUploadReader,
)
from apps.api.app.storage import SecureFileStorage


def multipart_body(parts: list[tuple[str, str, bytes]]) -> tuple[bytes, str]:
    boundary = "mindflow-boundary"
    body = bytearray()
    for field_name, filename, content in parts:
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            f'Content-Disposition: form-data; name="{field_name}"; '
            f'filename="{filename}"\r\n'.encode()
        )
        body.extend(b"Content-Type: text/plain\r\n\r\n")
        body.extend(content)
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())
    return bytes(body), boundary


def make_request(body: bytes, boundary: str, chunk_bytes: int = 5) -> Request:
    chunks = [
        body[index : index + chunk_bytes] for index in range(0, len(body), chunk_bytes)
    ]

    async def receive() -> dict[str, object]:
        if chunks:
            chunk = chunks.pop(0)
            return {"type": "http.request", "body": chunk, "more_body": bool(chunks)}
        return {"type": "http.request", "body": b"", "more_body": False}

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/upload",
            "headers": [
                (b"content-type", f"multipart/form-data; boundary={boundary}".encode())
            ],
        },
        receive,
    )


@pytest.mark.asyncio
async def test_streams_single_file_to_staging(tmp_path: Path) -> None:
    body, boundary = multipart_body([("file", "source.txt", b"MindFlow")])
    storage = SecureFileStorage(tmp_path)
    upload = await MultipartUploadReader(storage, 100).read(
        make_request(body, boundary)
    )
    assert upload.original_filename == "source.txt"
    assert upload.staged_file.size_bytes == 8
    with upload.staged_file.open() as source:
        assert source.read() == b"MindFlow"


@pytest.mark.asyncio
async def test_rejects_missing_or_multiple_files(tmp_path: Path) -> None:
    storage = SecureFileStorage(tmp_path)
    body, boundary = multipart_body([])
    with pytest.raises(DocumentApiError) as missing:
        await MultipartUploadReader(storage, 100).read(make_request(body, boundary))
    assert missing.value.code == "UPLOAD_EMPTY"

    body, boundary = multipart_body([("file", "a.txt", b"a"), ("file", "b.txt", b"b")])
    with pytest.raises(DocumentApiError) as multiple:
        await MultipartUploadReader(storage, 100).read(make_request(body, boundary))
    assert multiple.value.code == "MULTIPLE_FILES_NOT_ALLOWED"
    assert list(storage.tmp_root.iterdir()) == []


@pytest.mark.asyncio
async def test_interrupts_at_byte_limit_and_removes_partial_file(
    tmp_path: Path,
) -> None:
    body, boundary = multipart_body([("file", "source.txt", b"123456")])
    storage = SecureFileStorage(tmp_path)
    with pytest.raises(DocumentApiError) as raised:
        await MultipartUploadReader(storage, 5).read(make_request(body, boundary, 1))
    assert raised.value.code == "FILE_TOO_LARGE"
    assert list(storage.tmp_root.iterdir()) == []


@pytest.mark.asyncio
async def test_client_disconnect_removes_partial_file(tmp_path: Path) -> None:
    body, boundary = multipart_body([("file", "source.txt", b"content")])
    sent = False

    async def receive() -> dict[str, object]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body[:100], "more_body": True}
        return {"type": "http.disconnect"}

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/upload",
            "headers": [
                (b"content-type", f"multipart/form-data; boundary={boundary}".encode())
            ],
        },
        receive,
    )
    storage = SecureFileStorage(tmp_path)
    with pytest.raises(DocumentApiError) as raised:
        await MultipartUploadReader(storage, 100).read(request)
    assert raised.value.code == "UPLOAD_INTERRUPTED"
    assert list(storage.tmp_root.iterdir()) == []


@pytest.mark.asyncio
async def test_rejects_missing_multipart_boundary(tmp_path: Path) -> None:
    request = make_request(b"", "")
    storage = SecureFileStorage(tmp_path)
    with pytest.raises(DocumentApiError) as raised:
        await MultipartUploadReader(storage, 100).read(request)
    assert raised.value.code == "INVALID_MULTIPART"


@pytest.mark.asyncio
async def test_rejects_excess_multipart_epilogue_without_reading_unbounded_body(
    tmp_path: Path,
) -> None:
    body, boundary = multipart_body([("file", "source.txt", b"x")])
    body += b"x" * (MAX_MULTIPART_OVERHEAD_BYTES + 1)
    storage = SecureFileStorage(tmp_path)
    with pytest.raises(DocumentApiError) as raised:
        await MultipartUploadReader(storage, 1).read(make_request(body, boundary, 4096))
    assert raised.value.code == "FILE_TOO_LARGE"
    assert list(storage.tmp_root.iterdir()) == []
