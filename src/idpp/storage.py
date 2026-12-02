from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Protocol
from uuid import UUID

_CHUNK_SIZE = 64 * 1024
_MAX_FILENAME_BYTES = 512
_OBJECT_KEY_PATTERN = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{32}$")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_EXTENSION_MIME_TYPES = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


class InvalidDocument(Exception):
    pass


class DocumentTooLarge(Exception):
    pass


class UnsupportedDocumentType(Exception):
    pass


class StorageCollision(Exception):
    pass


@dataclass(frozen=True)
class StoredObject:
    storage_key: str
    byte_size: int
    mime_type: str
    sha256: str


class DocumentStorage(Protocol):
    def put(
        self,
        document_id: UUID,
        original_filename: str | None,
        source: BinaryIO,
        max_bytes: int,
    ) -> StoredObject: ...

    def open(self, storage_key: str) -> BinaryIO: ...

    def delete(self, storage_key: str) -> None: ...


class LocalFilesystemDocumentStore:
    """Private, UUID-keyed filesystem storage for original document bytes."""

    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()
        self.staging_root = self.root / ".staging"

    def put(
        self,
        document_id: UUID,
        original_filename: str | None,
        source: BinaryIO,
        max_bytes: int,
    ) -> StoredObject:
        extension = _validated_extension(original_filename)
        if max_bytes <= 0:
            raise ValueError("max_bytes must be positive.")

        self._ensure_private_directory(self.root)
        self._ensure_private_directory(self.staging_root)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".upload-",
            dir=self.staging_root,
        )
        temporary_path: Path | None = Path(temporary_name)
        destination_path: Path | None = None
        destination_created = False

        try:
            digest = sha256()
            prefix = bytearray()
            byte_size = 0

            source.seek(0)
            with os.fdopen(descriptor, "wb") as target:
                while chunk := source.read(_CHUNK_SIZE):
                    byte_size += len(chunk)
                    if byte_size > max_bytes:
                        raise DocumentTooLarge
                    digest.update(chunk)
                    if len(prefix) < 1024:
                        prefix.extend(chunk[: 1024 - len(prefix)])
                    target.write(chunk)

                if byte_size == 0:
                    raise InvalidDocument("The uploaded file is empty.")

                detected_mime_type = _detect_mime_type(bytes(prefix))
                if detected_mime_type is None:
                    raise UnsupportedDocumentType(
                        "The file content is not a supported PDF, PNG, or JPEG."
                    )
                if _EXTENSION_MIME_TYPES[extension] != detected_mime_type:
                    raise UnsupportedDocumentType(
                        "The filename extension does not match the detected file content."
                    )

                target.flush()
                os.fsync(target.fileno())

            storage_key = f"{document_id.hex[:2]}/{document_id.hex}"
            destination_path = self._path_for_key(storage_key)
            self._ensure_private_directory(destination_path.parent)
            try:
                os.link(temporary_path, destination_path)
            except FileExistsError as error:
                raise StorageCollision("The generated storage key already exists.") from error
            destination_created = True
            temporary_path.unlink()
            temporary_path = None
            self._fsync_directory(destination_path.parent)
            return StoredObject(
                storage_key=storage_key,
                byte_size=byte_size,
                mime_type=detected_mime_type,
                sha256=digest.hexdigest(),
            )
        except Exception:
            if destination_created and destination_path is not None:
                destination_path.unlink(missing_ok=True)
            raise
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def open(self, storage_key: str) -> BinaryIO:
        return self._path_for_key(storage_key).open("rb")

    def delete(self, storage_key: str) -> None:
        self._path_for_key(storage_key).unlink(missing_ok=True)

    def _path_for_key(self, storage_key: str) -> Path:
        if not _OBJECT_KEY_PATTERN.fullmatch(storage_key):
            raise ValueError("Invalid internal storage key.")
        path = self.root / storage_key
        if self.root not in path.resolve().parents:
            raise ValueError("Storage key resolves outside the private storage root.")
        return path

    @staticmethod
    def _ensure_private_directory(path: Path) -> None:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.is_symlink():
            raise OSError("Private storage directories cannot be symbolic links.")
        path.chmod(0o700)

    @staticmethod
    def _fsync_directory(path: Path) -> None:
        descriptor = os.open(path, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def _validated_extension(original_filename: str | None) -> str:
    if not original_filename or "\x00" in original_filename:
        raise InvalidDocument("A valid original filename is required.")
    if len(original_filename.encode("utf-8")) > _MAX_FILENAME_BYTES:
        raise InvalidDocument("The original filename is too long.")
    portable_name = original_filename.replace("\\", "/")
    extension = PurePosixPath(portable_name).suffix.lower()
    if extension not in _EXTENSION_MIME_TYPES:
        raise UnsupportedDocumentType("The filename extension is not supported.")
    return extension


def _detect_mime_type(prefix: bytes) -> str | None:
    if b"%PDF-" in prefix:
        return "application/pdf"
    if prefix.startswith(_PNG_SIGNATURE):
        return "image/png"
    if prefix.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None
