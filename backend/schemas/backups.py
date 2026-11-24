"""Schemas for the admin-only S3 backup download portal."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class BackupArchiveResponse(BaseModel):
    category: Literal["routine", "emergency"]
    filename: str
    size: int
    last_modified: datetime


class BackupArchiveListResponse(BaseModel):
    backups: list[BackupArchiveResponse]
