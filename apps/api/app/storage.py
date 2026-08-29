import hashlib
import os
import re
import stat
import time
import uuid
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, cast

FILE_KEY_PATTERN = re.compile(r"^[0-9a-f]{32}$")


class StorageError(RuntimeError):
    pass


class InvalidFileKey(StorageError):
    pass


class UnsafeStoragePath(StorageError):
    pass


class FileKeyCollision(StorageError):
    pass


class StorageLimitExceeded(StorageError):
    pass


@dataclass(frozen=True)
class StoredFile:
    file_key: str
    checksum: str
    size_bytes: int


class StagedFile:
    def __init__(
        self,
        storage: "SecureFileStorage",
        path: Path,
        checksum: str,
        size_bytes: int,
    ) -> None:
        self.storage = storage
        self.path = path
        self.checksum = checksum
        self.size_bytes = size_bytes
        self._published = False

    def open(self) -> BinaryIO:
        if self._published:
            raise StorageError("staged file has already been published")
        self.storage._assert_directory_chain(self.storage.tmp_root)
        return self.storage._open_regular_path(self.path)

    def publish(self, file_key: str) -> StoredFile:
        if self._published:
            raise StorageError("staged file has already been published")
        published_key = self.storage._publish_staged(self.path, file_key)
        self._published = True
        return StoredFile(published_key, self.checksum, self.size_bytes)

    def discard(self) -> None:
        if not self._published:
            self.path.unlink(missing_ok=True)


class StagingWriter:
    def __init__(
        self, storage: "SecureFileStorage", path: Path, descriptor: int, max_bytes: int
    ) -> None:
        self.storage = storage
        self.path = path
        self.max_bytes = max_bytes
        self._output: BinaryIO | None = os.fdopen(descriptor, "wb")
        self._digest = hashlib.sha256()
        self._size_bytes = 0

    def write(self, chunk: bytes) -> None:
        if self._output is None:
            raise StorageError("staging writer is closed")
        if self._size_bytes + len(chunk) > self.max_bytes:
            raise StorageLimitExceeded("staged file exceeds the configured limit")
        if not chunk:
            return
        self._output.write(chunk)
        self._digest.update(chunk)
        self._size_bytes += len(chunk)

    def finish(self) -> StagedFile:
        if self._output is None:
            raise StorageError("staging writer is closed")
        output = self._output
        self._output = None
        try:
            output.flush()
            os.fsync(output.fileno())
        finally:
            output.close()
        return StagedFile(
            self.storage, self.path, self._digest.hexdigest(), self._size_bytes
        )

    def discard(self) -> None:
        if self._output is not None:
            self._output.close()
            self._output = None
        self.path.unlink(missing_ok=True)


class SecureFileStorage:
    def __init__(self, storage_root: str | Path) -> None:
        self.root = Path(storage_root)
        self.files_root = self.root / "files"
        self.tmp_root = self.root / "tmp"
        self._initialize_directory(self.root)
        self._initialize_directory(self.files_root)
        self._initialize_directory(self.tmp_root)

    @staticmethod
    def validate_file_key(file_key: str) -> str:
        if not FILE_KEY_PATTERN.fullmatch(file_key):
            raise InvalidFileKey(
                "file_key must contain exactly 32 lowercase hex characters"
            )
        return file_key

    def generate_file_key(self) -> str:
        return uuid.uuid4().hex

    def create_staging_writer(self, max_bytes: int) -> StagingWriter:
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        self._assert_directory_chain(self.tmp_root)
        path = self.tmp_root / f"upload.{uuid.uuid4().hex}.tmp"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        flags |= getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags, 0o600)
        return StagingWriter(self, path, descriptor, max_bytes)

    def _initialize_directory(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        if path.is_symlink() or not path.is_dir():
            raise UnsafeStoragePath(
                f"storage component is not a real directory: {path}"
            )

    def _assert_directory_chain(self, path: Path) -> None:
        current = self.root
        if current.is_symlink() or not current.is_dir():
            raise UnsafeStoragePath("storage root is unavailable or is a symlink")
        relative = path.relative_to(self.root)
        for component in relative.parts:
            current = current / component
            if current.exists() and (current.is_symlink() or not current.is_dir()):
                raise UnsafeStoragePath(f"unsafe storage directory: {current}")

    def path_for(self, file_key: str) -> Path:
        key = self.validate_file_key(file_key)
        parent = self.files_root / key[:2]
        self._assert_directory_chain(parent)
        return parent / key

    def write(
        self, source: BinaryIO | Iterable[bytes], file_key: str | None = None
    ) -> StoredFile:
        key = (
            self.validate_file_key(file_key)
            if file_key is not None
            else self.generate_file_key()
        )
        destination = self.path_for(key)
        self._initialize_directory(destination.parent)
        self._assert_directory_chain(self.tmp_root)
        temp_path = self.tmp_root / f"{key}.{uuid.uuid4().hex}.tmp"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        flags |= getattr(os, "O_NOFOLLOW", 0)
        digest = hashlib.sha256()
        size_bytes = 0
        try:
            descriptor = os.open(temp_path, flags, 0o600)
            with os.fdopen(descriptor, "wb") as output:
                chunks = self._chunks(source)
                for chunk in chunks:
                    if not isinstance(chunk, bytes):
                        raise TypeError("file source must yield bytes")
                    if not chunk:
                        continue
                    output.write(chunk)
                    digest.update(chunk)
                    size_bytes += len(chunk)
                output.flush()
                os.fsync(output.fileno())
            try:
                os.link(temp_path, destination, follow_symlinks=False)
            except FileExistsError as exc:
                raise FileKeyCollision(f"file_key already exists: {key}") from exc
            self._fsync_directory(destination.parent)
            return StoredFile(key, digest.hexdigest(), size_bytes)
        finally:
            temp_path.unlink(missing_ok=True)

    @staticmethod
    def _chunks(source: BinaryIO | Iterable[bytes]) -> Iterator[bytes]:
        if hasattr(source, "read"):
            reader = cast(BinaryIO, source)
            while chunk := reader.read(1024 * 1024):
                yield chunk
            return
        yield from source

    @staticmethod
    def _fsync_directory(path: Path) -> None:
        if os.name == "nt":
            return
        descriptor = os.open(path, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def open(self, file_key: str) -> BinaryIO:
        path = self.path_for(file_key)
        return self._open_regular_path(path)

    def _open_regular_path(self, path: Path) -> BinaryIO:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(path, flags)
        except OSError as exc:
            raise StorageError("stored file cannot be opened") from exc
        file_stat = os.fstat(descriptor)
        if not stat.S_ISREG(file_stat.st_mode):
            os.close(descriptor)
            raise UnsafeStoragePath("stored object is not a regular file")
        return os.fdopen(descriptor, "rb")

    def _publish_staged(self, source: Path, file_key: str) -> str:
        key = self.validate_file_key(file_key)
        destination = self.path_for(key)
        self._initialize_directory(destination.parent)
        linked = False
        try:
            os.link(source, destination, follow_symlinks=False)
            linked = True
            self._fsync_directory(destination.parent)
        except FileExistsError as exc:
            raise FileKeyCollision(f"file_key already exists: {key}") from exc
        except Exception:
            if linked:
                destination.unlink(missing_ok=True)
            raise
        try:
            source.unlink(missing_ok=True)
        except OSError:
            pass
        return key

    def delete(self, file_key: str) -> bool:
        path = self.path_for(file_key)
        try:
            file_stat = path.lstat()
        except FileNotFoundError:
            return False
        if stat.S_ISLNK(file_stat.st_mode) or not stat.S_ISREG(file_stat.st_mode):
            raise UnsafeStoragePath("refusing to delete a non-regular stored object")
        path.unlink()
        return True

    def list_file_keys(self) -> Iterator[str]:
        self._assert_directory_chain(self.files_root)
        for prefix in self.files_root.iterdir():
            if (
                prefix.is_symlink()
                or not prefix.is_dir()
                or not re.fullmatch(r"[0-9a-f]{2}", prefix.name)
            ):
                continue
            for entry in prefix.iterdir():
                if (
                    FILE_KEY_PATTERN.fullmatch(entry.name)
                    and entry.is_file()
                    and not entry.is_symlink()
                ):
                    yield entry.name

    def find_orphans(
        self, owned_file_keys: set[str], min_age_seconds: int
    ) -> list[str]:
        cutoff = time.time() - min_age_seconds
        orphans: list[str] = []
        for file_key in self.list_file_keys():
            path = self.path_for(file_key)
            if file_key not in owned_file_keys and path.stat().st_mtime <= cutoff:
                orphans.append(file_key)
        return orphans

    def cleanup_orphans(
        self, owned_file_keys: set[str], min_age_seconds: int
    ) -> list[str]:
        removed: list[str] = []
        for file_key in self.find_orphans(owned_file_keys, min_age_seconds):
            if self.delete(file_key):
                removed.append(file_key)
        return removed
