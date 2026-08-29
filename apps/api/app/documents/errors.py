from collections.abc import Mapping


class DocumentApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Mapping[str, object] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = dict(details or {})
        self.headers = dict(headers or {})


def invalid_multipart(
    message: str = "The upload request is invalid.",
) -> DocumentApiError:
    return DocumentApiError(400, "INVALID_MULTIPART", message)
