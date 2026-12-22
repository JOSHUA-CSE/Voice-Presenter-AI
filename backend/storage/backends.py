from abc import ABC, abstractmethod
from pathlib import Path
from typing import BinaryIO
import os

from django.conf import settings


class StorageError(Exception):
    """Base error for storage operations."""


class StorageDeleteError(StorageError):
    """Raised when a local or remote file cannot be safely deleted."""


class StorageBackend(ABC):
    """Modular storage interface allowing future Cloudflare R2 / AWS S3 swap."""

    @abstractmethod
    def resolve_path(self, relative_path: str) -> Path:
        """Resolve and validate a storage-relative path."""

    @abstractmethod
    def save_bytes(self, relative_path: str, data: bytes) -> Path:
        """Persist bytes at relative_path."""

    @abstractmethod
    def open_file(self, relative_path: str) -> BinaryIO:
        """Open a stored file for authenticated binary streaming."""

    @abstractmethod
    def exists(self, relative_path: str) -> bool:
        """Return True if the file exists in storage."""

    @abstractmethod
    def delete_file(self, relative_path: str) -> bool:
        """Delete the stored file. Raises StorageDeleteError on failure."""


class LocalPrivateStorageBackend(StorageBackend):
    """Stores private prototype media strictly inside settings.MEDIA_ROOT."""

    def __init__(self, root: Path | None = None):
        self.root = Path(root or settings.MEDIA_ROOT).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve_path(self, relative_path: str) -> Path:
        cleaned = (relative_path or "").lstrip("/\\")
        if not cleaned:
            raise StorageError("Storage path cannot be empty.")
        candidate = (self.root / cleaned).resolve()
        if not candidate.is_relative_to(self.root):
            raise StorageError("Invalid storage path traversal attempt.")
        return candidate

    def save_bytes(self, relative_path: str, data: bytes) -> Path:
        target = self.resolve_path(relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.with_suffix(target.suffix + ".tmp")
        try:
            with open(tmp_path, "wb") as handle:
                handle.write(data)
            os.replace(tmp_path, target)
        except OSError as exc:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise StorageError("Failed to write private media file.") from exc
        return target

    def open_file(self, relative_path: str) -> BinaryIO:
        target = self.resolve_path(relative_path)
        if not target.is_file():
            raise FileNotFoundError(f"Stored file missing: {relative_path}")
        return open(target, "rb")

    def exists(self, relative_path: str) -> bool:
        target = self.resolve_path(relative_path)
        return target.is_file()

    def delete_file(self, relative_path: str) -> bool:
        if not relative_path:
            return False
        target = self.resolve_path(relative_path)
        if not target.exists():
            return False
        try:
            target.unlink()
            return True
        except OSError as exc:
            raise StorageDeleteError(
                "Could not delete the stored audio file from disk; database record left intact."
            ) from exc


def get_storage_backend() -> StorageBackend:
    """Factory returning the active storage backend (local private media for prototype)."""
    return LocalPrivateStorageBackend()

