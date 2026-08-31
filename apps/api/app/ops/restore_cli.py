import argparse
import json

from ..config import Settings
from ..db import create_database_engine, create_session_factory
from ..indexing.vector_store import ChromaVectorStore
from ..storage import SecureFileStorage
from .restore_verify import RestoreVerifier


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify an isolated MindFlow restore.")
    parser.add_argument("--expected-migration", required=True)
    parser.add_argument("--require-users", type=int, default=2)
    args = parser.parse_args()
    if args.require_users < 1:
        raise ValueError("require_users must be positive")

    settings = Settings()
    engine = create_database_engine(settings)
    session_factory = create_session_factory(engine)
    vector_store = ChromaVectorStore(settings.chroma_url, settings.chroma_collection)
    try:
        with session_factory() as session:
            result = RestoreVerifier(
                session,
                SecureFileStorage(settings.storage_root),
                vector_store,
            ).verify(
                expected_migration=args.expected_migration,
                require_users=args.require_users,
            )
        print(json.dumps(result.as_dict(), sort_keys=True))
    finally:
        vector_store.close()
        engine.dispose()


if __name__ == "__main__":
    main()
