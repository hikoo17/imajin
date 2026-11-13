"""Response contracts for database-backed VPS monitoring."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from schemas.iot import VpsMetricSample


class VpsHostInfo(BaseModel):
    hostname: str | None = None
    ip_address: str | None = None
    os_name: str | None = None
    os_version: str | None = None
    kernel_version: str | None = None
    architecture: str | None = None


class VpsFilesystem(BaseModel):
    mountpoint: str
    filesystem_type: str
    total_bytes: int = Field(gt=0)
    used_bytes: int = Field(ge=0)
    available_bytes: int = Field(ge=0)
    percent: float = Field(ge=0, le=100)
    read_only: bool


class VpsNetworkInterface(BaseModel):
    name: str
    status: Literal[
        "up",
        "down",
        "unknown",
        "dormant",
        "lowerlayerdown",
        "notpresent",
        "testing",
    ]
    mac_address: str | None = None
    mtu: int | None = Field(default=None, ge=68)
    rx_bytes: int = Field(ge=0)
    tx_bytes: int = Field(ge=0)


class VpsHealthReason(BaseModel):
    code: str
    severity: Literal["warning", "critical", "unknown"]
    message: str
    observed: float | None = None
    threshold: float | None = None


class VpsHealth(BaseModel):
    status: Literal["healthy", "degraded", "critical", "unknown"]
    score: int | None = Field(default=None, ge=0, le=100)
    reasons: list[VpsHealthReason]


class VpsOverviewResponse(BaseModel):
    source_id: str | None
    availability: Literal["online", "stale", "unknown"]
    last_seen_at: datetime | None
    stale_after_seconds: int
    host: VpsHostInfo
    latest: VpsMetricSample | None
    filesystems: list[VpsFilesystem]
    network_interfaces: list[VpsNetworkInterface]
    health: VpsHealth


class VpsHistoricalSample(VpsMetricSample):
    sample_count: int = Field(default=1, ge=1)


class VpsMetricsHistoryResponse(BaseModel):
    source_id: str | None
    period: Literal["1h", "6h", "24h", "7d", "30d"]
    start: datetime
    end: datetime
    bucket_seconds: int
    aggregated: bool
    samples: list[VpsHistoricalSample]
