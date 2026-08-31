import uuid
from collections.abc import Iterator
from pathlib import PurePath
from typing import Annotated, BinaryIO
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from ..auth.dependencies import get_current_user
from ..ops.dependencies import FileRateLimit, UploadRateLimit
from .dependencies import DocumentServices, get_document_services
from .schemas import (
    DocumentDetailResponse,
    DocumentListItem,
    DocumentListResponse,
    RebuildResponse,
    UploadResponse,
)
from .service import UploadDisposition, parse_range_header

router = APIRouter(
    prefix="/api/v1/projects/{project_id}/documents",
    dependencies=[Depends(get_current_user)],
)
DocumentServicesDependency = Annotated[DocumentServices, Depends(get_document_services)]


@router.post(
    "",
    response_model=UploadResponse,
    status_code=202,
    responses={
        200: {
            "model": UploadResponse,
            "description": "An already completed document was reused.",
        }
    },
    dependencies=[UploadRateLimit],
)
async def upload_document(
    project_id: uuid.UUID,
    request: Request,
    response: Response,
    services: DocumentServicesDependency,
) -> UploadResponse:
    incoming = await services.multipart.read(request)
    result = await run_in_threadpool(services.upload.upload, project_id, incoming)
    response.status_code = (
        200 if result.disposition == UploadDisposition.COMPLETED_REUSED else 202
    )
    return UploadResponse.from_entities(result.disposition, result.document, result.job)


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    project_id: uuid.UUID,
    services: DocumentServicesDependency,
) -> DocumentListResponse:
    entries = await run_in_threadpool(services.query.list, project_id)
    items = [
        DocumentListItem.from_entities(entry.document, entry.active_job)
        for entry in entries
    ]
    return DocumentListResponse(items=items, total=len(items))


@router.get("/{document_id}", response_model=DocumentDetailResponse)
async def get_document(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    services: DocumentServicesDependency,
) -> DocumentDetailResponse:
    detail = await run_in_threadpool(services.query.get, project_id, document_id)
    return DocumentDetailResponse.from_entities(
        detail.document, detail.active_job, detail.latest_job
    )


@router.delete("/{document_id}", status_code=204)
async def delete_document(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    services: DocumentServicesDependency,
) -> Response:
    await run_in_threadpool(services.delete.delete, project_id, document_id)
    return Response(status_code=204)


@router.post("/{document_id}/rebuild", response_model=RebuildResponse, status_code=202)
async def rebuild_document(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    services: DocumentServicesDependency,
) -> RebuildResponse:
    result = await run_in_threadpool(services.rebuild.rebuild, project_id, document_id)
    return RebuildResponse.from_entities(
        result.disposition.value, result.document, result.job
    )


@router.get("/{document_id}/content", dependencies=[FileRateLimit])
async def get_document_content(
    project_id: uuid.UUID,
    document_id: uuid.UUID,
    request: Request,
    services: DocumentServicesDependency,
) -> StreamingResponse:
    content = await run_in_threadpool(services.content.open, project_id, document_id)
    try:
        byte_range = parse_range_header(
            request.headers.get("range"), content.size_bytes
        )
        if byte_range is None:
            status_code = 200
            content_length = content.size_bytes
        else:
            content.file.seek(byte_range.start)
            status_code = 206
            content_length = byte_range.length
    except Exception:
        content.file.close()
        raise

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Disposition": _content_disposition(content.filename),
        "Content-Length": str(content_length),
        "X-Content-Type-Options": "nosniff",
    }
    if byte_range is not None:
        headers["Content-Range"] = (
            f"bytes {byte_range.start}-{byte_range.end}/{content.size_bytes}"
        )
    return StreamingResponse(
        _file_chunks(content.file, content_length, services.chunk_bytes),
        status_code=status_code,
        media_type=content.mime_type,
        headers=headers,
    )


def _file_chunks(file: BinaryIO, remaining: int, chunk_bytes: int) -> Iterator[bytes]:
    try:
        while remaining > 0:
            chunk = file.read(min(chunk_bytes, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk
    finally:
        file.close()


def _content_disposition(filename: str) -> str:
    suffix = PurePath(filename).suffix.lower()
    fallback = f"document{suffix}" if suffix.isascii() else "document"
    encoded = quote(filename, safe="")
    return f"inline; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"
