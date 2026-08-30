from enum import Enum


class ChatErrorCode(str, Enum):
    PROJECT_NOT_FOUND = "PROJECT_NOT_FOUND"
    PROJECT_DELETING = "PROJECT_DELETING"
    SESSION_NOT_FOUND = "SESSION_NOT_FOUND"
    MESSAGE_NOT_FOUND = "MESSAGE_NOT_FOUND"
    MESSAGE_NOT_ASSISTANT = "MESSAGE_NOT_ASSISTANT"
    NOTE_NOT_FOUND = "NOTE_NOT_FOUND"
    NOTE_ALREADY_EXISTS = "NOTE_ALREADY_EXISTS"
    CHAT_PERSISTENCE_FAILED = "CHAT_PERSISTENCE_FAILED"
    INVALID_NOTE_QUERY = "INVALID_NOTE_QUERY"


class ChatError(Exception):
    def __init__(
        self, code: ChatErrorCode, message: str, *, status_code: int | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.safe_message = message
        self.status_code = status_code
