"""Validated API contracts for the security monitoring module."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


Severity = Literal["info", "low", "medium", "high", "critical"]
IncidentStatus = Literal["new", "investigating", "resolved", "false_positive"]


class SecurityEventResponse(BaseModel):
    id: int
    event_uid: str
    collector_id: str
    incident_uid: str | None
    rule_id: str | None
    event_type: str
    source: str
    source_ip: str | None
    username: str | None
    destination_port: int | None
    protocol: str | None
    target_service: str | None
    severity: Severity
    classification: str
    action: str
    description: str
    metadata: dict[str, Any]
    observed_at: datetime
    received_at: datetime
    raw_event: str | None = None


class IncidentAuditResponse(BaseModel):
    id: int
    action: str
    previous_value: dict[str, Any] | None
    new_value: dict[str, Any] | None
    performed_by: int | None
    created_at: datetime


class SecurityIncidentResponse(BaseModel):
    id: int
    incident_uid: str
    collector_id: str
    rule_id: str | None
    incident_type: str
    title: str
    description: str
    severity: Severity
    source_ip: str | None
    target_service: str | None
    destination_port: int | None
    occurrences: int
    status: IncidentStatus
    detection_state: Literal["active", "quiet"]
    first_detected: datetime
    last_detected: datetime
    evidence: list[Any]
    recommended_action: str
    created_at: datetime
    updated_at: datetime
    audits: list[IncidentAuditResponse] = Field(default_factory=list)


class DetectionRuleResponse(BaseModel):
    id: str
    rule_name: str
    rule_type: str
    description: str
    enabled: bool
    threshold: int
    time_window_seconds: int
    sustained_seconds: int | None
    severity: Severity
    recommended_action: str
    config: dict[str, Any]
    sync_status: str
    triggered_count: int
    last_detected_at: datetime | None
    last_synced_at: datetime | None
    updated_at: datetime


class DetectionRuleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    threshold: int | None = Field(default=None, ge=1, le=100_000)
    time_window_seconds: int | None = Field(default=None, ge=10, le=86_400)
    sustained_seconds: int | None = Field(default=None, ge=10, le=86_400)
    severity: Severity | None = None

    @model_validator(mode="after")
    def includes_change(self):
        if not self.model_fields_set:
            raise ValueError("at least one rule field must be provided")
        for field_name in self.model_fields_set - {"sustained_seconds"}:
            if getattr(self, field_name) is None:
                raise ValueError(f"{field_name} must not be null")
        return self


class IncidentStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: IncidentStatus


class PaginatedEventsResponse(BaseModel):
    items: list[SecurityEventResponse]
    total: int
    page: int
    page_size: int
    pages: int


class PaginatedIncidentsResponse(BaseModel):
    items: list[SecurityIncidentResponse]
    total: int
    page: int
    page_size: int
    pages: int


class ThreatTrendPoint(BaseModel):
    timestamp: datetime
    total: int
    critical: int
    high: int
    medium: int
    low: int


class IncidentContainmentResponse(BaseModel):
    status: Literal["contained", "uncontained"]
    method: Literal["fail2ban", "firewall", "mikrotik_firewall"] | None = None
    observed_at: datetime | None = None
    summary: str


class SecurityOverviewResponse(BaseModel):
    generated_at: datetime
    total_incidents_today: int
    active_incidents: int
    contained_incidents: int
    uncontained_incidents: int
    critical_threats: int
    failed_ssh_attempts: int
    unique_suspicious_ips: int
    security_status: Literal["healthy", "monitoring", "elevated", "critical", "offline"]
    trend: list[ThreatTrendPoint]
    priority_incident: SecurityIncidentResponse | None = None
    priority_containment: IncidentContainmentResponse | None = None


class IncidentGuidanceResponse(BaseModel):
    incident_id: int
    incident_uid: str
    generated_at: datetime
    generated_by: Literal["hermes"]
    provider: str
    model: str
    summary: str
    actions: list[str] = Field(min_length=1, max_length=5)
    verification: list[str] = Field(default_factory=list, max_length=4)
    cautions: list[str] = Field(default_factory=list, max_length=3)


class CollectorHealthResponse(BaseModel):
    collector_id: str
    status: str
    version: str | None
    started_at: datetime | None
    last_heartbeat_at: datetime
    last_event_at: datetime | None
    online: bool
    sources: list[Any]
    capabilities: dict[str, Any]
    snapshot: dict[str, Any]
    diagnostics: dict[str, Any]


class SecurityHealthResponse(BaseModel):
    status: Literal["ok", "degraded", "offline"]
    generated_at: datetime
    collectors: list[CollectorHealthResponse]
