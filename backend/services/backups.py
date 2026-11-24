"""Read-only access to encrypted VPS backup archives in Amazon S3."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import BinaryIO, Iterator, Literal

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from config import Settings


logger = logging.getLogger(__name__)
BackupCategory = Literal["routine", "emergency"]
_FILENAME_PATTERNS: dict[BackupCategory, re.Pattern[str]] = {
    "routine": re.compile(r"^vps-scheduled-(\d{8})-(\d{6})\.age$"),
    "emergency": re.compile(r"^vps-emergency-(\d{8})-(\d{6})\.age$"),
}


class BackupNotConfiguredError(RuntimeError):
    """Raised when the S3 backup portal has not been configured."""


class BackupNotFoundError(RuntimeError):
    """Raised when an archive does not exist or its identifier is invalid."""


class BackupStorageError(RuntimeError):
    """Raised when S3 cannot list or retrieve an archive."""


@dataclass(frozen=True, slots=True)
class BackupArchive:
    category: BackupCategory
    filename: str
    size: int
    last_modified: datetime


@dataclass(slots=True)
class BackupDownload:
    filename: str
    size: int
    body: BinaryIO

    def iter_chunks(self, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
        try:
            while chunk := self.body.read(chunk_size):
                yield chunk
        finally:
            self.body.close()


def _valid_archive_filename(category: BackupCategory, filename: str) -> bool:
    match = _FILENAME_PATTERNS[category].fullmatch(filename)
    if match is None:
        return False
    try:
        datetime.strptime("".join(match.groups()), "%Y%m%d%H%M%S")
    except ValueError:
        return False
    return True


class BackupService:
    """List and stream only the known encrypted archive name patterns."""

    def __init__(self, settings: Settings) -> None:
        self._bucket = settings.backup_s3_bucket
        self._region = settings.backup_s3_region
        self._prefixes: dict[BackupCategory, str] = {
            "routine": settings.backup_s3_routine_prefix,
            "emergency": settings.backup_s3_emergency_prefix,
        }
        self._list_limit = settings.backup_s3_list_limit
        self._client = None

    def _require_configured(self) -> None:
        if not self._bucket:
            raise BackupNotConfiguredError("Backup downloads are not configured")

    def _s3(self):
        self._require_configured()
        if self._client is None:
            self._client = boto3.client("s3", region_name=self._region)
        return self._client

    def _key(self, category: BackupCategory, filename: str) -> str:
        if not _valid_archive_filename(category, filename):
            raise BackupNotFoundError("Backup archive not found")
        return f"{self._prefixes[category]}/{filename}"

    @staticmethod
    def _storage_error(action: str, exc: Exception) -> BackupStorageError:
        logger.warning("S3 backup %s failed: %s", action, type(exc).__name__)
        return BackupStorageError(f"Could not {action} backup archives")

    def list_backups(self) -> list[BackupArchive]:
        client = self._s3()
        archives: list[BackupArchive] = []
        try:
            for category, prefix in self._prefixes.items():
                paginator = client.get_paginator("list_objects_v2")
                pages = paginator.paginate(
                    Bucket=self._bucket,
                    Prefix=f"{prefix}/",
                    PaginationConfig={"MaxItems": self._list_limit},
                )
                for page in pages:
                    for item in page.get("Contents", []):
                        key = str(item.get("Key") or "")
                        expected_prefix = f"{prefix}/"
                        if not key.startswith(expected_prefix):
                            continue
                        filename = key[len(expected_prefix) :]
                        if "/" in filename or not _valid_archive_filename(category, filename):
                            continue
                        modified = item.get("LastModified")
                        if not isinstance(modified, datetime):
                            continue
                        if modified.tzinfo is None:
                            modified = modified.replace(tzinfo=UTC)
                        archives.append(
                            BackupArchive(
                                category=category,
                                filename=filename,
                                size=max(0, int(item.get("Size") or 0)),
                                last_modified=modified,
                            )
                        )
        except (BotoCoreError, ClientError, ValueError, TypeError) as exc:
            raise self._storage_error("list", exc) from exc

        archives.sort(key=lambda archive: archive.last_modified, reverse=True)
        return archives[: self._list_limit]

    def open_backup(
        self,
        category: BackupCategory,
        filename: str,
    ) -> BackupDownload:
        key = self._key(category, filename)
        try:
            response = self._s3().get_object(Bucket=self._bucket, Key=key)
        except ClientError as exc:
            error_code = str(exc.response.get("Error", {}).get("Code") or "")
            if error_code in {"404", "NoSuchKey", "NotFound"}:
                raise BackupNotFoundError("Backup archive not found") from exc
            raise self._storage_error("download", exc) from exc
        except BotoCoreError as exc:
            raise self._storage_error("download", exc) from exc

        body = response.get("Body")
        size = response.get("ContentLength")
        if body is None or not hasattr(body, "read"):
            raise BackupStorageError("S3 returned an invalid backup archive")
        try:
            content_length = int(size)
        except (TypeError, ValueError) as exc:
            body.close()
            raise BackupStorageError("S3 returned an invalid backup archive size") from exc
        if content_length < 1:
            body.close()
            raise BackupStorageError("S3 returned an empty backup archive")
        return BackupDownload(filename=filename, size=content_length, body=body)
