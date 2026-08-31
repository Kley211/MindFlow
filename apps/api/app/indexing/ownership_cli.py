import argparse
import json

from ..config import Settings
from ..db import (
    SqlAlchemyUnitOfWork,
    create_database_engine,
    create_session_factory,
)
from .ownership_rebuild import VectorOwnershipRebuilder, postgres_ownership_reader
from .vector_store import ChromaVectorStore


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Repair user_id metadata on active MindFlow vectors."
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--batch-size", type=int, default=200)
    args = parser.parse_args()

    settings = Settings()
    engine = create_database_engine(settings)
    session_factory = create_session_factory(engine)
    vector_store = ChromaVectorStore(settings.chroma_url, settings.chroma_collection)
    try:
        reader = postgres_ownership_reader(
            lambda: SqlAlchemyUnitOfWork(session_factory)
        )
        result = VectorOwnershipRebuilder(
            reader, vector_store, args.batch_size
        ).rebuild(dry_run=args.dry_run)
        print(json.dumps(result.__dict__, sort_keys=True))
    finally:
        vector_store.close()
        engine.dispose()


if __name__ == "__main__":
    main()
