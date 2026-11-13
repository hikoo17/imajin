"""Validated responses for MikroTik monitoring."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class MikrotikInterface(BaseModel):
    name: str
    type: str
    running: bool
    disabled: bool
    slave: bool
    rx_bytes: int = Field(ge=0)
    tx_bytes: int = Field(ge=0)
    rx_packets: int = Field(ge=0)
    tx_packets: int = Field(ge=0)
    rx_drops: int = Field(ge=0)
    tx_drops: int = Field(ge=0)
    tx_queue_drops: int = Field(ge=0)
    rx_errors: int = Field(ge=0)
    tx_errors: int = Field(ge=0)


class MikrotikService(BaseModel):
    name: str
    port: int = Field(ge=0, le=65535)
    protocol: str
    disabled: bool


class MikrotikDevice(BaseModel):
    identity: str
    model: str
    routeros_version: str
    architecture: str
    cpu_count: int = Field(ge=1, le=1024)
    missing_traffic_interfaces: list[str] = Field(default_factory=list)


class MikrotikMetricSample(BaseModel):
    timestamp: datetime
    cpu_percent: float = Field(ge=0, le=100)
    memory_percent: float = Field(ge=0, le=100)
    memory_used_bytes: int = Field(ge=0)
    memory_total_bytes: int = Field(gt=0)
    storage_percent: float = Field(ge=0, le=100)
    storage_used_bytes: int = Field(ge=0)
    storage_total_bytes: int = Field(gt=0)
    temperature_celsius: float | None = Field(default=None, ge=0, le=250)
    uptime_seconds: int = Field(ge=0)
    network_rx_bytes: int = Field(ge=0)
    network_tx_bytes: int = Field(ge=0)
    network_rx_bytes_per_second: float | None = Field(default=None, ge=0)
    network_tx_bytes_per_second: float | None = Field(default=None, ge=0)
    active_connections: int = Field(ge=0)
    connected_devices: int = Field(ge=0)
    running_interfaces: int = Field(ge=0)
    interface_count: int = Field(ge=0)
    interface_errors: int = Field(ge=0)
    interface_drops: int = Field(ge=0)


class MikrotikHealthReason(BaseModel):
    code: str
    severity: Literal["warning", "critical", "unknown"]
    message: str
    observed: float | None = None
    threshold: float | None = None


class MikrotikHealth(BaseModel):
    status: Literal["healthy", "degraded", "critical", "unknown"]
    score: int | None = Field(default=None, ge=0, le=100)
    reasons: list[MikrotikHealthReason]


class MikrotikOverviewResponse(BaseModel):
    source_id: str | None
    availability: Literal["online", "stale", "unknown"]
    last_seen_at: datetime | None
    stale_after_seconds: int
    device: MikrotikDevice | None
    latest: MikrotikMetricSample | None
    interfaces: list[MikrotikInterface]
    services: list[MikrotikService]
    health: MikrotikHealth
    configuration_required: bool


class MikrotikHistoricalSample(MikrotikMetricSample):
    sample_count: int = Field(default=1, ge=1)


class MikrotikMetricsHistoryResponse(BaseModel):
    source_id: str | None
    period: Literal["1h", "6h", "24h", "7d", "30d"]
    start: datetime
    end: datetime
    bucket_seconds: int
    aggregated: bool
    samples: list[MikrotikHistoricalSample]
