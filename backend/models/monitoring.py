"""Persistent VPS and MikroTik inventory and time-series metrics."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, Float, Index, Integer, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class VpsHostState(Base):
    __tablename__ = "vps_host_state"
    __table_args__ = (Index("ix_vps_host_state_last_seen", "last_seen_at"),)

    source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    hostname: Mapped[str | None] = mapped_column(String(253), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    os_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    os_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    kernel_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    architecture: Mapped[str | None] = mapped_column(String(32), nullable=True)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=300)
    filesystems: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    network_interfaces: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class VpsMetric(Base):
    __tablename__ = "vps_metrics"
    __table_args__ = (
        UniqueConstraint("source_id", "observed_at", name="uq_vps_metrics_source_time"),
        Index("ix_vps_metrics_source_time", "source_id", "observed_at"),
        Index("ix_vps_metrics_observed_at", "observed_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    cpu_percent: Mapped[float] = mapped_column(Float, nullable=False)
    cpu_count: Mapped[int] = mapped_column(Integer, nullable=False)
    cpu_per_core_percent: Mapped[list[float]] = mapped_column(JSON, nullable=False, default=list)
    memory_percent: Mapped[float] = mapped_column(Float, nullable=False)
    memory_total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    memory_used_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    memory_available_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    memory_cached_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    memory_buffers_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    swap_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    swap_total_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    swap_used_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    disk_percent: Mapped[float] = mapped_column(Float, nullable=False)
    disk_total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    disk_used_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    disk_available_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    disk_read_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    disk_write_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    disk_read_bytes_per_second: Mapped[float | None] = mapped_column(Float, nullable=True)
    disk_write_bytes_per_second: Mapped[float | None] = mapped_column(Float, nullable=True)
    disk_read_operations: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    disk_write_operations: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    load_1: Mapped[float] = mapped_column(Float, nullable=False)
    load_5: Mapped[float] = mapped_column(Float, nullable=False)
    load_15: Mapped[float] = mapped_column(Float, nullable=False)
    network_rx_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    network_tx_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    network_rx_bytes_per_second: Mapped[float | None] = mapped_column(Float, nullable=True)
    network_tx_bytes_per_second: Mapped[float | None] = mapped_column(Float, nullable=True)
    uptime_seconds: Mapped[int] = mapped_column(BigInteger, nullable=False)
    process_count: Mapped[int] = mapped_column(nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )


class MikrotikDeviceState(Base):
    __tablename__ = "mikrotik_device_state"
    __table_args__ = (Index("ix_mikrotik_device_last_seen", "last_seen_at"),)

    source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    identity: Mapped[str] = mapped_column(String(128), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    routeros_version: Mapped[str] = mapped_column(String(64), nullable=False)
    architecture: Mapped[str] = mapped_column(String(32), nullable=False)
    cpu_count: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    interfaces: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    services: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    missing_traffic_interfaces: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class MikrotikMetric(Base):
    __tablename__ = "mikrotik_metrics"
    __table_args__ = (
        UniqueConstraint(
            "source_id",
            "observed_at",
            name="uq_mikrotik_metrics_source_time",
        ),
        Index("ix_mikrotik_metrics_source_time", "source_id", "observed_at"),
        Index("ix_mikrotik_metrics_observed_at", "observed_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    cpu_percent: Mapped[float] = mapped_column(Float, nullable=False)
    memory_percent: Mapped[float] = mapped_column(Float, nullable=False)
    memory_used_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    memory_total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_percent: Mapped[float] = mapped_column(Float, nullable=False)
    storage_used_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    temperature_celsius: Mapped[float | None] = mapped_column(Float, nullable=True)
    uptime_seconds: Mapped[int] = mapped_column(BigInteger, nullable=False)
    network_rx_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    network_tx_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    network_rx_bytes_per_second: Mapped[float | None] = mapped_column(Float, nullable=True)
    network_tx_bytes_per_second: Mapped[float | None] = mapped_column(Float, nullable=True)
    active_connections: Mapped[int] = mapped_column(Integer, nullable=False)
    connected_devices: Mapped[int] = mapped_column(Integer, nullable=False)
    running_interfaces: Mapped[int] = mapped_column(Integer, nullable=False)
    interface_count: Mapped[int] = mapped_column(Integer, nullable=False)
    interface_errors: Mapped[int] = mapped_column(BigInteger, nullable=False)
    interface_drops: Mapped[int] = mapped_column(BigInteger, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
