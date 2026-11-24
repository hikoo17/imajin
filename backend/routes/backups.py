"""Admin-only endpoints for downloading encrypted S3 backup archives."""

from __future__ import annotations

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from models.auth import User
from schemas.backups import BackupArchiveListResponse, BackupArchiveResponse
from services.auth import require_admin
from services.backups import (
    BackupNotConfiguredError,
    BackupNotFoundError,
    BackupStorageError,
)


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin/backups", tags=["backup-downloads"])


def _backup_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, BackupNotFoundError):
        return HTTPException(status_code=404, detail="Backup archive not found")
    if isinstance(exc, BackupNotConfiguredError):
        return HTTPException(status_code=503, detail="Backup downloads are not configured")
    return HTTPException(status_code=502, detail="Backup storage is unavailable")


@router.get("", response_model=BackupArchiveListResponse)
def list_backup_archives(
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
) -> BackupArchiveListResponse:
    try:
        archives = request.app.state.backups.list_backups()
    except (BackupNotConfiguredError, BackupStorageError) as exc:
        raise _backup_http_error(exc) from exc
    return BackupArchiveListResponse(
        backups=[
            BackupArchiveResponse(
                category=archive.category,
                filename=archive.filename,
                size=archive.size,
                last_modified=archive.last_modified,
            )
            for archive in archives
        ]
    )


@router.get("/{category}/{filename}/download")
def download_backup_archive(
    category: Literal["routine", "emergency"],
    filename: str,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
) -> StreamingResponse:
    try:
        archive = request.app.state.backups.open_backup(category, filename)
    except (BackupNotConfiguredError, BackupNotFoundError, BackupStorageError) as exc:
        raise _backup_http_error(exc) from exc

    logger.info(
        "Admin %s downloaded encrypted backup %s/%s",
        admin.username,
        category,
        archive.filename,
    )
    return StreamingResponse(
        archive.iter_chunks(),
        media_type="application/vnd.age",
        headers={
            "Content-Disposition": f'attachment; filename="{archive.filename}"',
            "Content-Length": str(archive.size),
            "Cache-Control": "private, no-store",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
            "X-Accel-Buffering": "no",
        },
    )
