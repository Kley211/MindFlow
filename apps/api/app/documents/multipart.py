from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_multipart import MultipartParser
from python_multipart.multipart import parse_options_header
from starlette.requests import ClientDisconnect, Request

from ..storage import (
    SecureFileStorage,
    StagedFile,
    StagingWriter,
    StorageLimitExceeded,
)
from .errors import DocumentApiError, invalid_multipart

if TYPE_CHECKING:
    from python_multipart.multipart import MultipartCallbacks

MAX_MULTIPART_OVERHEAD_BYTES = 64 * 1024


@dataclass(frozen=True)
class IncomingUpload:
    original_filename: str
    declared_mime_type: str
    staged_file: StagedFile


def _decode_parameter(value: bytes) -> str:
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return value.decode("latin-1")


class _MultipartState:
    def __init__(self, storage: SecureFileStorage, max_bytes: int) -> None:
        self.storage = storage
        self.max_bytes = max_bytes
        self.header_field = bytearray()
        self.header_value = bytearray()
        self.headers: dict[bytes, bytes] = {}
        self.writer: StagingWriter | None = None
        self.staged_file: StagedFile | None = None
        self.filename: str | None = None
        self.mime_type = "application/octet-stream"
        self.file_count = 0

    def on_part_begin(self) -> None:
        self.header_field.clear()
        self.header_value.clear()
        self.headers = {}

    def on_header_field(self, data: bytes, start: int, end: int) -> None:
        self.header_field.extend(data[start:end])

    def on_header_value(self, data: bytes, start: int, end: int) -> None:
        self.header_value.extend(data[start:end])

    def on_header_end(self) -> None:
        name = bytes(self.header_field).lower()
        self.headers[name] = bytes(self.header_value)
        self.header_field.clear()
        self.header_value.clear()

    def on_headers_finished(self) -> None:
        disposition, options = parse_options_header(
            self.headers.get(b"content-disposition")
        )
        if disposition != b"form-data" or options.get(b"name") != b"file":
            raise invalid_multipart("Only the file upload field is accepted.")
        filename = options.get(b"filename")
        if filename is None:
            raise invalid_multipart("The file field must contain a filename.")
        self.file_count += 1
        if self.file_count > 1:
            raise DocumentApiError(
                400,
                "MULTIPLE_FILES_NOT_ALLOWED",
                "Only one file can be uploaded per request.",
            )
        self.filename = _decode_parameter(filename)
        raw_mime = self.headers.get(b"content-type", b"application/octet-stream")
        self.mime_type = _decode_parameter(raw_mime)
        self.writer = self.storage.create_staging_writer(self.max_bytes)

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        if self.writer is None:
            raise invalid_multipart()
        try:
            self.writer.write(data[start:end])
        except StorageLimitExceeded as exc:
            raise DocumentApiError(
                413,
                "FILE_TOO_LARGE",
                "The uploaded file exceeds the maximum allowed size.",
                {"max_bytes": self.max_bytes},
            ) from exc

    def on_part_end(self) -> None:
        if self.writer is None:
            raise invalid_multipart()
        self.staged_file = self.writer.finish()
        self.writer = None

    def on_end(self) -> None:
        return None

    def callbacks(self) -> MultipartCallbacks:
        return {
            "on_part_begin": self.on_part_begin,
            "on_header_field": self.on_header_field,
            "on_header_value": self.on_header_value,
            "on_header_end": self.on_header_end,
            "on_headers_finished": self.on_headers_finished,
            "on_part_data": self.on_part_data,
            "on_part_end": self.on_part_end,
            "on_end": self.on_end,
        }

    def discard(self) -> None:
        if self.writer is not None:
            self.writer.discard()
            self.writer = None
        if self.staged_file is not None:
            self.staged_file.discard()


class MultipartUploadReader:
    def __init__(self, storage: SecureFileStorage, max_bytes: int) -> None:
        self.storage = storage
        self.max_bytes = max_bytes

    async def read(self, request: Request) -> IncomingUpload:
        content_type = request.headers.get("content-type", "")
        try:
            media_type, options = parse_options_header(content_type)
        except Exception as exc:
            raise invalid_multipart() from exc
        boundary = options.get(b"boundary")
        if media_type != b"multipart/form-data":
            raise DocumentApiError(
                415,
                "UNSUPPORTED_FILE_TYPE",
                "The request must use multipart/form-data.",
            )
        if not boundary:
            raise invalid_multipart("The multipart boundary is missing.")
        state = _MultipartState(self.storage, self.max_bytes)
        max_body_bytes = self.max_bytes + MAX_MULTIPART_OVERHEAD_BYTES
        received_bytes = 0
        try:
            parser = MultipartParser(
                boundary, state.callbacks(), max_size=max_body_bytes
            )
            async for chunk in request.stream():
                received_bytes += len(chunk)
                if received_bytes > max_body_bytes:
                    raise DocumentApiError(
                        413,
                        "FILE_TOO_LARGE",
                        "The upload request exceeds the maximum allowed size.",
                        {"max_file_bytes": self.max_bytes},
                    )
                parser.write(chunk)
            parser.finalize()
        except DocumentApiError:
            state.discard()
            raise
        except ClientDisconnect as exc:
            state.discard()
            raise DocumentApiError(
                400, "UPLOAD_INTERRUPTED", "The upload was interrupted."
            ) from exc
        except Exception as exc:
            state.discard()
            raise invalid_multipart() from exc
        if state.file_count == 0 or state.staged_file is None or state.filename is None:
            state.discard()
            raise DocumentApiError(400, "UPLOAD_EMPTY", "No upload file was provided.")
        return IncomingUpload(state.filename, state.mime_type, state.staged_file)
