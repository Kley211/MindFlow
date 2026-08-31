from types import TracebackType
from typing import Self

from sqlalchemy.orm import Session, sessionmaker

from .repositories import (
    AuthSessionRepository,
    ChatMessageRepository,
    ChatSessionRepository,
    ChunkRepository,
    DocumentJobRepository,
    DocumentRepository,
    InvitationRepository,
    NoteRepository,
    ProjectRepository,
    SecurityEventRepository,
    UserModelUsageRepository,
    UserRepository,
)


class SqlAlchemyUnitOfWork:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.session_factory = session_factory

    def __enter__(self) -> Self:
        self.session = self.session_factory()
        self.projects = ProjectRepository(self.session)
        self.users = UserRepository(self.session)
        self.model_usage = UserModelUsageRepository(self.session)
        self.invitations = InvitationRepository(self.session)
        self.auth_sessions = AuthSessionRepository(self.session)
        self.security_events = SecurityEventRepository(self.session)
        self.documents = DocumentRepository(self.session)
        self.chunks = ChunkRepository(self.session)
        self.document_jobs = DocumentJobRepository(self.session)
        self.chat_sessions = ChatSessionRepository(self.session)
        self.chat_messages = ChatMessageRepository(self.session)
        self.notes = NoteRepository(self.session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if exc_type is not None:
            self.session.rollback()
        self.session.close()

    def commit(self) -> None:
        self.session.commit()

    def rollback(self) -> None:
        self.session.rollback()

    def flush(self) -> None:
        self.session.flush()
