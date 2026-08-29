import hashlib
from pathlib import Path

import pytest

from apps.api.app.storage import SecureFileStorage, StorageLimitExceeded


def test_staging_writer_enforces_exact_limit(tmp_path: Path) -> None:
    storage = SecureFileStorage(tmp_path)
    writer = storage.create_staging_writer(5)
    writer.write(b"12")
    writer.write(b"345")
    staged = writer.finish()
    assert staged.size_bytes == 5
    assert staged.checksum == hashlib.sha256(b"12345").hexdigest()


def test_staging_writer_rejects_over_limit_and_can_discard(tmp_path: Path) -> None:
    storage = SecureFileStorage(tmp_path)
    writer = storage.create_staging_writer(5)
    writer.write(b"12345")
    with pytest.raises(StorageLimitExceeded):
        writer.write(b"6")
    writer.discard()
    assert list(storage.tmp_root.iterdir()) == []


def test_staged_publication_is_exclusive_and_removes_temp(tmp_path: Path) -> None:
    storage = SecureFileStorage(tmp_path)
    writer = storage.create_staging_writer(10)
    writer.write(b"content")
    staged = writer.finish()
    stored = staged.publish("a" * 32)
    assert stored.size_bytes == 7
    assert list(storage.tmp_root.iterdir()) == []
    with storage.open(stored.file_key) as source:
        assert source.read() == b"content"


def test_default_100_mib_file_boundary(tmp_path: Path) -> None:
    limit = 100 * 1024 * 1024
    storage = SecureFileStorage(tmp_path)
    writer = storage.create_staging_writer(limit)
    chunk = b"x" * (1024 * 1024)
    for _ in range(100):
        writer.write(chunk)
    with pytest.raises(StorageLimitExceeded):
        writer.write(b"x")
    staged = writer.finish()
    assert staged.size_bytes == limit
    staged.discard()
