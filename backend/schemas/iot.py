"""Validated request and response models for IoT routes."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


ActivityState = Literal["NORMAL", "ABNORMAL"]


class ActivityCommandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity: ActivityState
    area: str = Field(min_length=1, max_length=32)

    @field_validator("area")
    @classmethod
    def normalize_area(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("area must not be blank")
        if any(ord(character) < 32 for character in value):
            raise ValueError("area contains unsupported control characters")
        return value


class RequestedActivityState(BaseModel):
    activity: ActivityState
    area: str


class SecurityEvent(BaseModel):
    event_id: str
    incident_id: str | None
    activity: ActivityState
    area: str
    source: str
    event_type: str
    severity: Literal["info", "low", "medium", "high", "critical"]
    message: str
    source_ip: str | None
    timestamp: datetime
    action: Literal["OPENED", "STATE", "CLEARED"]
    rule_id: str | None
    observed_count: int
    active_incidents: int


class VpsMetricSample(BaseModel):
    timestamp: datetime
    cpu_percent: float = Field(ge=0, le=100)
    cpu_count: int = Field(ge=1, le=1024)
    cpu_per_core_percent: list[float] = Field(default_factory=list, max_length=1024)
    memory_percent: float = Field(ge=0, le=100)
    memory_used_bytes: int = Field(ge=0)
    memory_total_bytes: int = Field(gt=0)
    memory_available_bytes: int | None = Field(default=None, ge=0)
    memory_cached_bytes: int = Field(ge=0)
    memory_buffers_bytes: int | None = Field(default=None, ge=0)
    swap_percent: float | None = Field(default=None, ge=0, le=100)
    swap_used_bytes: int | None = Field(default=None, ge=0)
    swap_total_bytes: int | None = Field(default=None, ge=0)
    disk_percent: float = Field(ge=0, le=100)
    disk_used_bytes: int = Field(ge=0)
    disk_total_bytes: int = Field(gt=0)
    disk_available_bytes: int | None = Field(default=None, ge=0)
    disk_read_bytes: int | None = Field(default=None, ge=0)
    disk_write_bytes: int | None = Field(default=None, ge=0)
    disk_read_bytes_per_second: float | None = Field(default=None, ge=0)
    disk_write_bytes_per_second: float | None = Field(default=None, ge=0)
    disk_read_operations: int | None = Field(default=None, ge=0)
    disk_write_operations: int | None = Field(default=None, ge=0)
    load_1: float = Field(ge=0)
    load_5: float = Field(ge=0)
    load_15: float = Field(ge=0)
    network_rx_bytes: int = Field(ge=0)
    network_tx_bytes: int = Field(ge=0)
    network_rx_bytes_per_second: float | None = Field(default=None, ge=0)
    network_tx_bytes_per_second: float | None = Field(default=None, ge=0)
    uptime_seconds: int = Field(ge=0)
    process_count: int = Field(ge=0)


class VpsMetricsResponse(BaseModel):
    source_id: str = "vps"
    schema_version: int = 1
    interval_seconds: int = 300
    host: dict = Field(default_factory=dict)
    filesystems: list[dict] = Field(default_factory=list)
    network_interfaces: list[dict] = Field(default_factory=list)
    latest: VpsMetricSample | None
    history: list[VpsMetricSample]


class DeviceStatusResponse(BaseModel):
    device: Literal["esp8266"]
    connection: Literal["online", "offline", "unknown"]
    buzzer: Literal["ON", "OFF", "UNKNOWN"]
    led: Literal["ON", "OFF", "UNKNOWN"]
    red_led: Literal["ON", "OFF", "UNKNOWN"]
    green_led: Literal["ON", "OFF", "UNKNOWN"]
    activity: Literal["NORMAL", "ABNORMAL", "UNKNOWN"]
    area: str | None
    alert: bool
    security_event: SecurityEvent | None
    last_updated: datetime | None
    mqtt_connection: Literal[
        "not_configured", "connecting", "connected", "disconnected", "error", "stopped"
    ]
    version: int


class ActivityCommandPublishedResponse(BaseModel):
    command_id: str
    publication_status: Literal["published"]
    device_receipt: Literal["unconfirmed"]
    requested: RequestedActivityState
    baseline_version: int
    published_at: datetime
    message: str


class DemoResetPublishedResponse(BaseModel):
    request_id: str
    publication_status: Literal["published"]
    published_at: datetime
    message: str
