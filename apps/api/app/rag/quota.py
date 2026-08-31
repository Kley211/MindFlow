import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from ..auth.context import current_user_id
from ..services import UnitOfWorkFactory
from .errors import RagError, RagErrorCode


@dataclass(frozen=True)
class ModelCallReservation:
    service: "ModelQuotaService"
    owner_id: uuid.UUID
    usage_date: date

    def complete(
        self, prompt_tokens: int | None, completion_tokens: int | None
    ) -> None:
        self.service.complete(
            self.owner_id,
            self.usage_date,
            (prompt_tokens or 0) + (completion_tokens or 0),
        )

    def release(self) -> None:
        self.service.release(self.owner_id, self.usage_date)


class ModelQuotaService:
    def __init__(self, uow_factory: UnitOfWorkFactory, daily_call_limit: int) -> None:
        self.uow_factory = uow_factory
        self.daily_call_limit = daily_call_limit

    def reserve(self) -> ModelCallReservation | None:
        if self.daily_call_limit <= 0:
            return None
        owner_id = current_user_id.get()
        if owner_id is None:
            return None
        usage_date = datetime.now(UTC).date()
        with self.uow_factory() as uow:
            reserved = uow.model_usage.reserve_call(
                owner_id, usage_date, self.daily_call_limit
            )
            uow.commit()
        if not reserved:
            tomorrow = datetime.combine(
                usage_date + timedelta(days=1), datetime.min.time(), tzinfo=UTC
            )
            retry_after_seconds = max(
                1, int((tomorrow - datetime.now(UTC)).total_seconds())
            )
            raise RagError(
                RagErrorCode.MODEL_QUOTA_EXCEEDED,
                "The daily model call quota has been reached.",
                retry_after_seconds=retry_after_seconds,
            )
        return ModelCallReservation(self, owner_id, usage_date)

    def complete(self, owner_id: uuid.UUID, usage_date: date, tokens: int) -> None:
        with self.uow_factory() as uow:
            uow.model_usage.add_tokens(owner_id, usage_date, max(0, tokens))
            uow.commit()

    def release(self, owner_id: uuid.UUID, usage_date: date) -> None:
        with self.uow_factory() as uow:
            uow.model_usage.release_call(owner_id, usage_date)
            uow.commit()
