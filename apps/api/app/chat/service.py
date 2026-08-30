import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError

from ..db.enums import ChatRole
from ..db.models import ChatMessage, ChatSession, Note
from ..projects.errors import ProjectError
from ..projects.service import require_project
from ..services import UnitOfWorkFactory
from .errors import ChatError, ChatErrorCode


@dataclass(frozen=True)
class NoteResult:
    note: Note
    created: bool


class ChatService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self.uow_factory = uow_factory

    def create_session(
        self, project_id: uuid.UUID, title: str | None = None
    ) -> ChatSession:
        clean_title = (title or "New conversation").strip() or "New conversation"
        with self.uow_factory() as uow:
            self._require_project(uow, project_id)
            session = uow.chat_sessions.add(
                ChatSession(project_id=project_id, title=clean_title)
            )
            uow.commit()
            return session

    def list_sessions(self, project_id: uuid.UUID) -> list[ChatSession]:
        with self.uow_factory() as uow:
            self._require_project(uow, project_id)
            return list(uow.chat_sessions.list_for_project(project_id))

    def get_session(self, project_id: uuid.UUID, session_id: uuid.UUID) -> ChatSession:
        with self.uow_factory() as uow:
            self._require_project(uow, project_id)
            session = uow.chat_sessions.get_for_project(project_id, session_id)
            if session is None:
                raise ChatError(
                    ChatErrorCode.SESSION_NOT_FOUND, "The chat session was not found."
                )
            return session

    def list_messages(
        self, project_id: uuid.UUID, session_id: uuid.UUID
    ) -> list[ChatMessage]:
        with self.uow_factory() as uow:
            self._require_project(uow, project_id)
            if uow.chat_sessions.get_for_project(project_id, session_id) is None:
                raise ChatError(
                    ChatErrorCode.SESSION_NOT_FOUND, "The chat session was not found."
                )
            return list(uow.chat_messages.list_for_session(session_id))

    def save_note(self, project_id: uuid.UUID, message_id: uuid.UUID) -> NoteResult:
        with self.uow_factory() as uow:
            self._require_project(uow, project_id)
            message = uow.chat_messages.get_for_project(project_id, message_id)
            if message is None:
                raise ChatError(
                    ChatErrorCode.MESSAGE_NOT_FOUND, "The chat message was not found."
                )
            if message.role != ChatRole.ASSISTANT:
                raise ChatError(
                    ChatErrorCode.MESSAGE_NOT_ASSISTANT,
                    "Only assistant messages can be saved as notes.",
                )
            existing = uow.notes.find_by_source_message(project_id, message_id)
            if existing is not None:
                return NoteResult(existing, False)
            session = uow.chat_sessions.get(message.session_id)
            question = ""
            if session is not None:
                messages = list(uow.chat_messages.list_for_session(session.id))
                prior = [
                    item
                    for item in messages
                    if item.created_at < message.created_at
                    and item.role == ChatRole.USER
                ]
                if prior:
                    question = prior[-1].content
            note = uow.notes.add(
                Note(
                    project_id=project_id,
                    source_message_id=message.id,
                    question=question or "Saved answer",
                    answer=message.content,
                    answer_mode=message.answer_mode,
                    citations_json=list(message.citations_json),
                )
            )
            try:
                uow.commit()
            except IntegrityError:
                uow.rollback()
                existing = uow.notes.find_by_source_message(project_id, message_id)
                if existing is None:
                    raise ChatError(
                        ChatErrorCode.CHAT_PERSISTENCE_FAILED,
                        "The note could not be saved.",
                    )
                return NoteResult(existing, False)
            return NoteResult(note, True)

    def list_notes(
        self, project_id: uuid.UUID, search: str = "", limit: int = 100
    ) -> list[Note]:
        clean_search = " ".join(search.split())
        if len(clean_search) > 200:
            raise ChatError(
                ChatErrorCode.INVALID_NOTE_QUERY,
                "The note search query is too long.",
                status_code=422,
            )
        with self.uow_factory() as uow:
            self._require_project(uow, project_id)
            return list(uow.notes.list_for_project(project_id, clean_search, limit))

    def get_note(self, project_id: uuid.UUID, note_id: uuid.UUID) -> Note:
        with self.uow_factory() as uow:
            self._require_project(uow, project_id)
            note = uow.notes.get_for_project(project_id, note_id)
            if note is None:
                raise ChatError(ChatErrorCode.NOTE_NOT_FOUND, "The note was not found.")
            return note

    def update_note(
        self, project_id: uuid.UUID, note_id: uuid.UUID, addition: str
    ) -> Note:
        with self.uow_factory() as uow:
            self._require_project(uow, project_id)
            note = uow.notes.get_for_project(project_id, note_id)
            if note is None:
                raise ChatError(ChatErrorCode.NOTE_NOT_FOUND, "The note was not found.")
            note.addition = addition.strip() or None
            note.updated_at = datetime.now(UTC)
            uow.commit()
            return note

    def delete_note(self, project_id: uuid.UUID, note_id: uuid.UUID) -> None:
        with self.uow_factory() as uow:
            self._require_project(uow, project_id)
            note = uow.notes.get_for_project(project_id, note_id)
            if note is None:
                return
            uow.notes.delete(note)
            uow.commit()

    @staticmethod
    def _require_project(uow, project_id: uuid.UUID) -> None:
        try:
            require_project(uow, project_id)
        except ProjectError as exc:
            code = (
                ChatErrorCode.PROJECT_NOT_FOUND
                if exc.status_code == 404
                else ChatErrorCode.PROJECT_DELETING
            )
            raise ChatError(
                code, exc.safe_message, status_code=exc.status_code
            ) from exc
