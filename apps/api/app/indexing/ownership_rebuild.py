from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..db.repositories import VectorOwnership
from ..services import UnitOfWorkFactory
from .errors import IndexingError, IndexingErrorCode
from .models import VectorMetadataRecord
from .vector_store import VectorStore

OwnershipReader = Callable[[str | None, int], Sequence[VectorOwnership]]


@dataclass(frozen=True)
class VectorOwnershipRebuildResult:
    scanned: int
    repaired: int
    dry_run: bool


def postgres_ownership_reader(uow_factory: UnitOfWorkFactory) -> OwnershipReader:
    def read(after_vector_id: str | None, limit: int) -> Sequence[VectorOwnership]:
        with uow_factory() as uow:
            return uow.chunks.list_active_vector_ownership(after_vector_id, limit)

    return read


class VectorOwnershipRebuilder:
    def __init__(
        self,
        reader: OwnershipReader,
        vector_store: VectorStore,
        batch_size: int = 200,
    ) -> None:
        if batch_size < 1 or batch_size > 5000:
            raise ValueError("batch_size must be between 1 and 5000")
        self.reader = reader
        self.vector_store = vector_store
        self.batch_size = batch_size

    def rebuild(self, *, dry_run: bool = False) -> VectorOwnershipRebuildResult:
        scanned = 0
        repaired = 0
        after_vector_id: str | None = None
        while batch := self.reader(after_vector_id, self.batch_size):
            ids = [item.vector_id for item in batch]
            metadata_by_id = self.vector_store.get_metadata(ids)
            missing = sorted(set(ids) - set(metadata_by_id))
            if missing:
                raise IndexingError(
                    IndexingErrorCode.VECTOR_STORE_UNAVAILABLE,
                    f"The vector store is missing {len(missing)} active vectors.",
                )
            updates: list[VectorMetadataRecord] = []
            for item in batch:
                metadata = metadata_by_id[item.vector_id]
                owner_id = str(item.owner_id)
                if metadata.get("user_id") == owner_id:
                    continue
                updates.append(
                    VectorMetadataRecord(
                        item.vector_id,
                        {**metadata, "user_id": owner_id},
                    )
                )
            if updates and not dry_run:
                self.vector_store.update_metadata(updates)
                verified = self.vector_store.get_metadata(
                    [record.id for record in updates]
                )
                if any(
                    verified.get(record.id, {}).get("user_id")
                    != record.metadata["user_id"]
                    for record in updates
                ):
                    raise IndexingError(
                        IndexingErrorCode.VECTOR_WRITE_FAILED,
                        "The vector ownership update could not be verified.",
                    )
            scanned += len(batch)
            repaired += len(updates)
            after_vector_id = batch[-1].vector_id
        return VectorOwnershipRebuildResult(scanned, repaired, dry_run)
