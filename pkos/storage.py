"""Immutable acquisition storage and provenance ledger."""

from __future__ import annotations

import hashlib
from contextlib import contextmanager
import threading
import errno
import json
import mimetypes
import os
import re
import shutil
import stat
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, Dict, List, Optional

from .jsonutil import canonical_json


class AcquisitionError(ValueError):
    """Raised when source material cannot be safely acquired."""


REQUIRED_ACQUISITION_FIELDS = {
    "id": str,
    "acquired_at": str,
    "kind": str,
    "original_path": str,
    "raw_object": str,
    "sha256": str,
    "bytes": int,
    "media_type": str,
}


class _HashingReader:
    """File wrapper that hashes exactly the bytes copied from a source."""

    def __init__(self, source_file: BinaryIO) -> None:
        self.source_file = source_file
        self.digest = hashlib.sha256()
        self.bytes_read = 0

    def read(self, size: int = -1) -> bytes:
        block = self.source_file.read(size)
        self.digest.update(block)
        self.bytes_read += len(block)
        return block


def checksum_file(source_path: Path) -> str:
    """Return the SHA-256 digest of a file without modifying it."""
    digest = hashlib.sha256()
    with source_path.open("rb") as source_file:
        for block in iter(lambda: source_file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class Workspace:
    """Paths and operations for one self-contained PKOS workspace."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).expanduser().resolve()
        self.raw_objects = self.root / "data" / "raw" / "objects"
        self.control = self.root / "data" / "control"
        self.ledger = self.control / "acquisitions.jsonl"
        self.derived = self.root / "data" / "derived"
        self.database = self.derived / "pkos.db"
        self._writer_mutex = threading.RLock()
        self._writer_depth = 0

    @contextmanager
    def writer_lock(self):
        """Advisory, fail-fast single-writer guard; never steal a stale lock.

        The OS releases flock when its process closes/exits. The lock file is a
        stable coordination inode, not a PID/sentinel that must be deleted.
        Reentrant calls on this Workspace are allowed only in the owning thread.
        """
        if not self._writer_mutex.acquire(blocking=False):
            raise AcquisitionError("workspace is busy; retry after its writer finishes")
        descriptor = None
        try:
            if self._writer_depth:
                self._writer_depth += 1
                try:
                    yield
                finally:
                    self._writer_depth -= 1
                return
            try:
                import fcntl
            except ImportError as error:
                raise AcquisitionError("workspace locking requires a supported Unix host") from error
            self.initialize()
            lock_path = self.control / ".writer.lock"
            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            try:
                descriptor = os.open(lock_path, flags, 0o600)
                if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                    raise AcquisitionError("workspace lock is not a regular file")
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise AcquisitionError("workspace is busy; retry after its writer finishes") from error
            except OSError as error:
                if error.errno == errno.ELOOP:
                    raise AcquisitionError("workspace lock must not be a symbolic link") from error
                raise
            self._writer_depth = 1
            try:
                yield
            finally:
                self._writer_depth = 0
        finally:
            if descriptor is not None:
                os.close(descriptor)
            self._writer_mutex.release()

    def initialize(self) -> None:
        """Create workspace directories without replacing existing data."""
        self.raw_objects.mkdir(parents=True, exist_ok=True)
        self.control.mkdir(parents=True, exist_ok=True)
        self.derived.mkdir(parents=True, exist_ok=True)

    def acquire_file(
        self,
        source_path: Path,
        *,
        kind: str,
        label: Optional[str] = None,
        media_type: Optional[str] = None,
        original_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Copy a regular file into raw storage and append provenance."""
        with self.writer_lock():
            return self._acquire_file(
                source_path, kind=kind, label=label, media_type=media_type,
                original_path=original_path,
            )

    def _acquire_file(
        self, source_path: Path, *, kind: str, label: Optional[str] = None,
        media_type: Optional[str] = None, original_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        source = Path(source_path).expanduser()
        if source.is_symlink():
            raise AcquisitionError(f"refusing symbolic link: {source}")
        if not source.is_file():
            raise AcquisitionError(f"source is not a regular file: {source}")
        if not kind.strip():
            raise AcquisitionError("source kind must not be empty")

        self.initialize()
        # Refuse a damaged/interrupted ledger before adding another object or
        # joining a fresh JSON record onto an unterminated final record.
        self.acquisitions()
        if self.ledger.exists() and self.ledger.stat().st_size:
            with self.ledger.open("rb") as ledger_file:
                ledger_file.seek(-1, os.SEEK_END)
                if ledger_file.read(1) != b"\n":
                    raise AcquisitionError(
                        "acquisition ledger has no final newline; preserve raw/control "
                        "and review the final record before repairing it"
                    )
        temporary_path, checksum, byte_count = self._stage_source(source)
        try:
            object_path = self.raw_objects / checksum[:2] / checksum
            object_path.parent.mkdir(parents=True, exist_ok=True)
            self._install_staged_object(temporary_path, object_path, checksum)
        finally:
            temporary_path.unlink(missing_ok=True)

        guessed_type = mimetypes.guess_type(source.name)[0]
        record: Dict[str, Any] = {
            "id": str(uuid.uuid4()),
            "acquired_at": datetime.now(timezone.utc).isoformat(),
            "kind": kind.strip(),
            "original_path": original_path or str(source.resolve()),
            "raw_object": object_path.relative_to(self.root).as_posix(),
            "sha256": checksum,
            "bytes": byte_count,
            "media_type": media_type or guessed_type or "application/octet-stream",
            "label": label,
        }
        self._append_record(record)
        return record

    def acquire_directory(
        self, source_path: Path, *, kind: str, label: Optional[str] = None
    ) -> Dict[str, Any]:
        """Acquire a directory as a deterministic, non-recursive-safe ZIP."""
        with self.writer_lock():
            return self._acquire_directory(source_path, kind=kind, label=label)

    def _acquire_directory(
        self, source_path: Path, *, kind: str, label: Optional[str] = None
    ) -> Dict[str, Any]:
        source = Path(source_path).expanduser()
        if source.is_symlink() or not source.is_dir():
            raise AcquisitionError(f"source is not a regular directory: {source}")

        source_resolved = source.resolve()
        control_resolved = self.control.resolve()
        if (
            source_resolved == control_resolved
            or source_resolved in control_resolved.parents
        ):
            raise AcquisitionError("source directory contains the workspace control path")

        self.initialize()

        descriptor, temporary_name = tempfile.mkstemp(
            prefix="pkos-snapshot-", suffix=".zip", dir=str(self.control)
        )
        os.close(descriptor)
        temporary_path = Path(temporary_name)
        try:
            self._write_directory_zip(source, temporary_path)
            return self.acquire_file(
                temporary_path,
                kind=kind,
                label=label,
                media_type="application/zip",
                original_path=str(source_resolved),
            )
        finally:
            temporary_path.unlink(missing_ok=True)

    def acquisitions(self) -> List[Dict[str, Any]]:
        """Return provenance records in append order."""
        if not self.ledger.exists():
            return []
        records: List[Dict[str, Any]] = []
        seen_ids: Dict[str, Dict[str, Any]] = {}
        with self.ledger.open("r", encoding="utf-8") as ledger_file:
            for line_number, line in enumerate(ledger_file, start=1):
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as error:
                    raise AcquisitionError(
                        f"invalid acquisition ledger line {line_number}: {error.msg}; "
                        "preserve raw/control before reviewing an interrupted append"
                    ) from error
                validated = self._validate_record(record, line_number)
                acq_id = validated["id"]
                if acq_id in seen_ids:
                    raise AcquisitionError(
                        f"invalid acquisition ledger line {line_number}: duplicate acquisition ID {acq_id}"
                    )
                seen_ids[acq_id] = validated
                records.append(validated)
        return records

    @staticmethod
    def _validate_record(record: Any, line_number: int) -> Dict[str, Any]:
        if not isinstance(record, dict):
            raise AcquisitionError(
                f"invalid acquisition ledger line {line_number}: expected an object"
            )
        missing = sorted(REQUIRED_ACQUISITION_FIELDS.keys() - record.keys())
        if missing:
            raise AcquisitionError(
                f"invalid acquisition ledger line {line_number}: missing {', '.join(missing)}"
            )
        for field, expected_type in REQUIRED_ACQUISITION_FIELDS.items():
            if type(record[field]) is not expected_type:
                raise AcquisitionError(
                    f"invalid acquisition ledger line {line_number}: {field} has the wrong type"
                )
        raw_object = Path(record["raw_object"])
        if raw_object.is_absolute() or ".." in raw_object.parts:
            raise AcquisitionError(
                f"invalid acquisition ledger line {line_number}: unsafe raw_object path"
            )
        if not re.fullmatch(r"[0-9a-f]{64}", record["sha256"]):
            raise AcquisitionError(
                f"invalid acquisition ledger line {line_number}: invalid sha256"
            )
        if record["bytes"] < 0 or not record["kind"].strip():
            raise AcquisitionError(
                f"invalid acquisition ledger line {line_number}: invalid source metadata"
            )
        return record

    def _stage_source(self, source: Path) -> tuple[Path, str, int]:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".pkos-object-", dir=self.raw_objects
        )
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as target_file, self._open_regular_file(
                source
            ) as source_file:
                hashing_reader = _HashingReader(source_file)
                shutil.copyfileobj(hashing_reader, target_file, length=1024 * 1024)
                target_file.flush()
                os.fsync(target_file.fileno())
            return temporary_path, hashing_reader.digest.hexdigest(), hashing_reader.bytes_read
        except BaseException:
            temporary_path.unlink(missing_ok=True)
            raise

    @staticmethod
    def _install_staged_object(temporary_path: Path, target: Path, checksum: str) -> None:
        if target.exists():
            if checksum_file(target) != checksum:
                raise AcquisitionError(f"raw object failed checksum validation: {target}")
            return
        try:
            os.link(temporary_path, target)
        except FileExistsError:
            if checksum_file(target) != checksum:
                raise AcquisitionError(f"raw object failed checksum validation: {target}")
        except OSError as error:
            unsupported_link_errors = {
                errno.EXDEV,
                errno.EPERM,
                errno.EACCES,
                errno.ENOSYS,
                errno.ENOTSUP,
            }
            if error.errno not in unsupported_link_errors:
                raise
            if target.exists() and checksum_file(target) != checksum:
                raise AcquisitionError(f"raw object failed checksum validation: {target}")
            os.replace(temporary_path, target)

    @staticmethod
    def _open_regular_file(path: Path) -> BinaryIO:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(path, flags)
        except OSError as error:
            if error.errno == errno.ELOOP:
                raise AcquisitionError(f"refusing symbolic link in directory: {path}") from error
            raise
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.close(descriptor)
            raise AcquisitionError(f"unsupported directory entry: {path}")
        return os.fdopen(descriptor, "rb")

    def _append_record(self, record: Dict[str, Any]) -> None:
        encoded = (canonical_json(record) + "\n").encode("utf-8")
        descriptor = os.open(self.ledger, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(descriptor, "ab") as ledger_file:
            ledger_file.write(encoded)
            ledger_file.flush()
            os.fsync(ledger_file.fileno())
        dir_fd = os.open(self.control, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)

    @staticmethod
    def _write_directory_zip(source: Path, destination: Path) -> None:
        entries = sorted(source.rglob("*"), key=lambda path: path.relative_to(source).as_posix())
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in entries:
                if path.is_symlink():
                    raise AcquisitionError(f"refusing symbolic link in directory: {path}")
                if path.is_dir():
                    continue
                relative_name = path.relative_to(source).as_posix()
                info = zipfile.ZipInfo(relative_name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100600 << 16
                with Workspace._open_regular_file(path) as source_file, archive.open(
                    info, "w"
                ) as archive_file:
                    shutil.copyfileobj(source_file, archive_file, length=1024 * 1024)
