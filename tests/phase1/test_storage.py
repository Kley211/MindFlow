import hashlib
import io
import os
from pathlib import Path

import pytest

from apps.api.app.storage import (
    FileKeyCollision,
    InvalidFileKey,
    SecureFileStorage,
    UnsafeStoragePath,
)


@pytest.mark.parametrize(
    "file_key",
    ["../escape", "/absolute", "A" * 32, "a" * 31, "a" * 33, "a" * 31 + "\n"],
)
def test_rejects_invalid_file_keys(tmp_path: Path, file_key: str) -> None:
    storage = SecureFileStorage(tmp_path)
    with pytest.raises(InvalidFileKey):
        storage.path_for(file_key)


def test_streams_hashes_and_reads_file(tmp_path: Path) -> None:
    storage = SecureFileStorage(tmp_path)
    result = storage.write(io.BytesIO(b"mindflow"), "a" * 32)
    assert result.size_bytes == 8
    assert result.checksum == hashlib.sha256(b"mindflow").hexdigest()
    assert storage.path_for(result.file_key) == tmp_path / "files" / "aa" / ("a" * 32)
    with storage.open(result.file_key) as stored:
        assert stored.read() == b"mindflow"


def test_atomic_publication_never_overwrites(tmp_path: Path) -> None:
    storage = SecureFileStorage(tmp_path)
    storage.write(io.BytesIO(b"first"), "b" * 32)
    with pytest.raises(FileKeyCollision):
        storage.write(io.BytesIO(b"second"), "b" * 32)
    with storage.open("b" * 32) as stored:
        assert stored.read() == b"first"
    assert list((tmp_path / "tmp").iterdir()) == []


@pytest.mark.skipif(os.name == "nt", reason="Linux container security contract")
def test_rejects_symlink_prefix_escape(tmp_path: Path) -> None:
    storage = SecureFileStorage(tmp_path)
    outside = tmp_path.parent / "outside"
    outside.mkdir(exist_ok=True)
    prefix = storage.files_root / "cc"
    prefix.symlink_to(outside, target_is_directory=True)
    with pytest.raises(UnsafeStoragePath):
        storage.write(io.BytesIO(b"escape"), "c" * 32)


def test_orphan_age_gate(tmp_path: Path) -> None:
    storage = SecureFileStorage(tmp_path)
    old = storage.write(io.BytesIO(b"old"), "d" * 32)
    recent = storage.write(io.BytesIO(b"recent"), "e" * 32)
    os.utime(storage.path_for(old.file_key), (1, 1))
    assert storage.find_orphans(set(), min_age_seconds=60) == [old.file_key]
    assert recent.file_key not in storage.cleanup_orphans(set(), min_age_seconds=60)
