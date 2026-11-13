"""Persistent security events, incidents, rules, audits, and collector state."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


SEVERITY_CHECK = "severity IN ('info', 'low', 'medium', 'high', 'critical')"
INCIDENT_STATUS_CHECK = (
    "status IN ('new', 'investigating', 'resolved', 'false_positive')"
)
DETECTION_STATE_CHECK = "detection_state IN ('active', 'quiet')"


class SecurityEvent(Base):
    __tablename__ = "security_events"
    __table_args__ = (
        UniqueConstraint("event_uid", name="uq_security_events_event_uid"),
        CheckConstraint(SEVERITY_CHECK, name="ck_security_events_severity"),
        Index("ix_security_events_observed_at", "observed_at"),
        Index("ix_security_events_type_time", "event_type", "observed_at"),
        Index("ix_security_events_severity_time", "severity", "observed_at"),
        Index("ix_security_events_source_ip_time", "source_ip", "observed_at"),
        Index("ix_security_events_incident_uid", "incident_uid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    event_uid: Mapped[str] = mapped_column(String(64), nullable=False)
    collector_id: Mapped[str] = mapped_column(String(64), nullable=False)
    incident_uid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rule_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    source_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    username: Mapped[str | None] = mapped_column(String(128), nullable=True)
    destination_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    protocol: Mapped[str | None] = mapped_column(String(16), nullable=True)
    target_service: Mapped[str | None] = mapped_column(String(64), nullable=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    classification: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(24), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    raw_event: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSON,
        nullable=False,
        default=dict,
    )
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )


class SecurityIncident(Base):
    __tablename__ = "security_incidents"
    __table_args__ = (
        UniqueConstraint("incident_uid", name="uq_security_incidents_incident_uid"),
        CheckConstraint(SEVERITY_CHECK, name="ck_security_incidents_severity"),
        CheckConstraint(INCIDENT_STATUS_CHECK, name="ck_security_incidents_status"),
        CheckConstraint(
            DETECTION_STATE_CHECK,
            name="ck_security_incidents_detection_state",
        ),
        Index("ix_security_incidents_first_detected", "first_detected"),
        Index("ix_security_incidents_last_detected", "last_detected"),
        Index("ix_security_incidents_status_severity", "status", "severity"),
        Index("ix_security_incidents_source_ip", "source_ip"),
        Index("ix_security_incidents_rule_id", "rule_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    incident_uid: Mapped[str] = mapped_column(String(64), nullable=False)
    collector_id: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    incident_type: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    source_ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    target_service: Mapped[str | None] = mapped_column(String(64), nullable=True)
    destination_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    occurrences: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="new")
    detection_state: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active"
    )
    first_detected: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_detected: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    evidence: Mapped[list[Any]] = mapped_column(JSON, nullable=False, default=list)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    audits: Mapped[list["IncidentAuditHistory"]] = relationship(
        back_populates="incident",
        cascade="all, delete-orphan",
        order_by="IncidentAuditHistory.created_at.asc()",
    )


class DetectionRule(Base):
    __tablename__ = "detection_rules"
    __table_args__ = (
        CheckConstraint(SEVERITY_CHECK, name="ck_detection_rules_severity"),
        Index("ix_detection_rules_enabled", "enabled"),
        Index("ix_detection_rules_type", "rule_type"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    rule_name: Mapped[str] = mapped_column(String(160), nullable=False)
    rule_type: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    time_window_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    sustained_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    rule_config: Mapped[dict[str, Any]] = mapped_column(
        "config",
        JSON,
        nullable=False,
        default=dict,
    )
    collector_config: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    sync_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="unknown"
    )
    pending_request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    triggered_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_detected_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class IncidentAuditHistory(Base):
    __tablename__ = "incident_audit_history"
    __table_args__ = (
        Index("ix_incident_audit_incident_time", "incident_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("security_incidents.id", ondelete="CASCADE"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_value: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    new_value: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    performed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
    )

    incident: Mapped[SecurityIncident] = relationship(back_populates="audits")


class SecurityCollectorState(Base):
    __tablename__ = "security_collector_state"
    __table_args__ = (Index("ix_security_collector_heartbeat", "last_heartbeat_at"),)

    collector_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_heartbeat_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sources: Mapped[list[Any]] = mapped_column(JSON, nullable=False, default=list)
    capabilities: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    diagnostics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
