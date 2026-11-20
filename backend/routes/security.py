"""Admin-only REST and WebSocket endpoints for VPS security monitoring."""

from __future__ import annotations

import math
import ipaddress
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from database import get_db
from models.auth import User
from models.security import (
    DetectionRule,
    IncidentAuditHistory,
    SecurityCollectorState,
    SecurityEvent,
    SecurityIncident,
)
from schemas.security import (
    CollectorHealthResponse,
    DetectionRuleResponse,
    DetectionRuleUpdateRequest,
    IncidentStatusUpdateRequest,
    PaginatedEventsResponse,
    PaginatedIncidentsResponse,
    SecurityEventResponse,
    SecurityHealthResponse,
    SecurityIncidentResponse,
    SecurityOverviewResponse,
)
from services.auth import require_admin, websocket_user
from services.aws_iot import AwsIotError
from services.security import (
    collector_health_dict,
    detection_rule_dict,
    rule_sync_payload,
    security_event_dict,
    security_incident_dict,
    utc_now,
)


router = APIRouter(prefix="/api/security", tags=["security"])
websocket_router = APIRouter()
SeverityFilter = Literal["info", "low", "medium", "high", "critical"]
StatusFilter = Literal["new", "investigating", "resolved", "false_positive"]


def _naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _escaped_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _validate_filters(
    *,
    start_at: datetime | None,
    end_at: datetime | None,
    source_ip: str | None = None,
) -> None:
    if start_at and end_at and _naive_utc(start_at) > _naive_utc(end_at):
        raise HTTPException(status_code=422, detail="start_at must not be after end_at")
    if source_ip:
        try:
            ipaddress.ip_address(source_ip)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="source_ip is invalid") from exc


def _incident_or_404(db: Session, incident_id: int) -> SecurityIncident:
    incident = db.get(SecurityIncident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Security incident not found")
    return incident


@router.get("/overview", response_model=SecurityOverviewResponse)
def security_overview(
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    now = utc_now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    open_statuses = ("new", "investigating")
    total_today = int(
        db.scalar(
            select(func.count(SecurityIncident.id)).where(
                SecurityIncident.first_detected >= today
            )
        )
        or 0
    )
    critical = int(
        db.scalar(
            select(func.count(SecurityIncident.id)).where(
                SecurityIncident.severity == "critical",
                SecurityIncident.status.in_(open_statuses),
            )
        )
        or 0
    )
    failed_ssh = int(
        db.scalar(
            select(func.count(SecurityEvent.id)).where(
                SecurityEvent.event_type == "ssh_auth_failed",
                SecurityEvent.observed_at >= today,
            )
        )
        or 0
    )
    suspicious_ips = int(
        db.scalar(
            select(func.count(func.distinct(SecurityEvent.source_ip))).where(
                SecurityEvent.observed_at >= today,
                SecurityEvent.source_ip.is_not(None),
                SecurityEvent.classification.in_(("suspicious", "anomaly", "threat")),
            )
        )
        or 0
    )

    stale_cutoff = now - timedelta(seconds=request.app.state.settings.security_collector_stale_seconds)
    online_collectors = int(
        db.scalar(
            select(func.count(SecurityCollectorState.collector_id)).where(
                SecurityCollectorState.last_heartbeat_at >= stale_cutoff
            )
        )
        or 0
    )
    high_open = int(
        db.scalar(
            select(func.count(SecurityIncident.id)).where(
                SecurityIncident.severity == "high",
                SecurityIncident.status.in_(open_statuses),
            )
        )
        or 0
    )
    other_open = int(
        db.scalar(
            select(func.count(SecurityIncident.id)).where(
                SecurityIncident.status.in_(open_statuses)
            )
        )
        or 0
    )
    active_incidents = int(
        db.scalar(
            select(func.count(SecurityIncident.id)).where(
                SecurityIncident.status.in_(open_statuses),
                SecurityIncident.detection_state == "active",
            )
        )
        or 0
    )
    severity_priority = case(
        (SecurityIncident.severity == "critical", 5),
        (SecurityIncident.severity == "high", 4),
        (SecurityIncident.severity == "medium", 3),
        (SecurityIncident.severity == "low", 2),
        else_=1,
    )
    priority_incident = db.scalar(
        select(SecurityIncident)
        .where(
            SecurityIncident.status.in_(open_statuses),
            SecurityIncident.detection_state == "active",
        )
        .order_by(
            severity_priority.desc(),
            SecurityIncident.last_detected.desc(),
            SecurityIncident.id.desc(),
        )
        .limit(1)
    )
    if online_collectors == 0:
        security_status = "offline"
    elif critical:
        security_status = "critical"
    elif high_open:
        security_status = "elevated"
    elif other_open:
        security_status = "monitoring"
    else:
        security_status = "healthy"

    start = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
    incident_rows = db.execute(
        select(SecurityIncident.first_detected, SecurityIncident.severity).where(
            SecurityIncident.first_detected >= start
        )
    ).all()
    buckets: dict[datetime, dict[str, int]] = {
        start + timedelta(hours=index): {
            "total": 0,
            "critical": 0,
            "high": 0,
            "medium": 0,
            "low": 0,
        }
        for index in range(24)
    }
    for detected_at, severity in incident_rows:
        bucket = detected_at.replace(minute=0, second=0, microsecond=0)
        if bucket not in buckets:
            continue
        buckets[bucket]["total"] += 1
        if severity in buckets[bucket]:
            buckets[bucket][severity] += 1

    recent = db.scalars(
        select(SecurityEvent)
        .order_by(SecurityEvent.observed_at.desc(), SecurityEvent.id.desc())
        .limit(20)
    ).all()
    return {
        "generated_at": now,
        "total_incidents_today": total_today,
        "active_incidents": active_incidents,
        "critical_threats": critical,
        "failed_ssh_attempts": failed_ssh,
        "unique_suspicious_ips": suspicious_ips,
        "security_status": security_status,
        "trend": [
            {"timestamp": timestamp, **counts}
            for timestamp, counts in sorted(buckets.items())
        ],
        "recent_events": [security_event_dict(event, include_raw=False) for event in recent],
        "priority_incident": (
            security_incident_dict(priority_incident, include_audits=False)
            if priority_incident is not None
            else None
        ),
    }


def _event_query(
    *,
    severity: str | None,
    event_type: str | None,
    source: str | None,
    source_ip: str | None,
    start_at: datetime | None,
    end_at: datetime | None,
    search: str | None,
):
    statement = select(SecurityEvent)
    count_statement = select(func.count(SecurityEvent.id))
    conditions = []
    if severity:
        conditions.append(SecurityEvent.severity == severity)
    if event_type:
        conditions.append(SecurityEvent.event_type == event_type)
    if source:
        conditions.append(SecurityEvent.source == source)
    if source_ip:
        conditions.append(SecurityEvent.source_ip == source_ip)
    if start_at:
        conditions.append(SecurityEvent.observed_at >= _naive_utc(start_at))
    if end_at:
        conditions.append(SecurityEvent.observed_at <= _naive_utc(end_at))
    if search:
        pattern = f"%{_escaped_like(search.strip())}%"
        conditions.append(
            or_(
                SecurityEvent.description.like(pattern, escape="\\"),
                SecurityEvent.event_type.like(pattern, escape="\\"),
                SecurityEvent.source_ip.like(pattern, escape="\\"),
                SecurityEvent.username.like(pattern, escape="\\"),
            )
        )
    if conditions:
        statement = statement.where(*conditions)
        count_statement = count_statement.where(*conditions)
    return statement, count_statement


def _paginated_events(
    db: Session,
    *,
    page: int,
    page_size: int,
    include_raw: bool,
    severity: str | None,
    event_type: str | None,
    source: str | None,
    source_ip: str | None,
    start_at: datetime | None,
    end_at: datetime | None,
    search: str | None,
) -> dict:
    _validate_filters(start_at=start_at, end_at=end_at, source_ip=source_ip)
    statement, count_statement = _event_query(
        severity=severity,
        event_type=event_type,
        source=source,
        source_ip=source_ip,
        start_at=start_at,
        end_at=end_at,
        search=search,
    )
    total = int(db.scalar(count_statement) or 0)
    rows = db.scalars(
        statement.order_by(SecurityEvent.observed_at.desc(), SecurityEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [security_event_dict(item, include_raw=include_raw) for item in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, math.ceil(total / page_size)),
    }


@router.get("/events", response_model=PaginatedEventsResponse)
def list_security_events(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    severity: SeverityFilter | None = None,
    event_type: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$"),
    source: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$"),
    source_ip: str | None = Query(default=None, min_length=2, max_length=45),
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    search: str | None = Query(default=None, min_length=1, max_length=120),
) -> dict:
    return _paginated_events(
        db,
        page=page,
        page_size=page_size,
        include_raw=False,
        severity=severity,
        event_type=event_type,
        source=source,
        source_ip=source_ip,
        start_at=start_at,
        end_at=end_at,
        search=search,
    )


@router.get("/logs", response_model=PaginatedEventsResponse)
def list_security_logs(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    severity: SeverityFilter | None = None,
    event_type: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$"),
    source: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$"),
    source_ip: str | None = Query(default=None, min_length=2, max_length=45),
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    search: str | None = Query(default=None, min_length=1, max_length=120),
) -> dict:
    return _paginated_events(
        db,
        page=page,
        page_size=page_size,
        include_raw=True,
        severity=severity,
        event_type=event_type,
        source=source,
        source_ip=source_ip,
        start_at=start_at,
        end_at=end_at,
        search=search,
    )


@router.get("/incidents", response_model=PaginatedIncidentsResponse)
def list_security_incidents(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    severity: SeverityFilter | None = None,
    status: StatusFilter | None = None,
    category: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$"),
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    search: str | None = Query(default=None, min_length=1, max_length=120),
) -> dict:
    _validate_filters(start_at=start_at, end_at=end_at)
    statement = select(SecurityIncident)
    count_statement = select(func.count(SecurityIncident.id))
    conditions = []
    if severity:
        conditions.append(SecurityIncident.severity == severity)
    if status:
        conditions.append(SecurityIncident.status == status)
    if category:
        conditions.append(SecurityIncident.incident_type == category)
    if start_at:
        conditions.append(SecurityIncident.first_detected >= _naive_utc(start_at))
    if end_at:
        conditions.append(SecurityIncident.first_detected <= _naive_utc(end_at))
    if search:
        pattern = f"%{_escaped_like(search.strip())}%"
        conditions.append(
            or_(
                SecurityIncident.incident_uid.like(pattern, escape="\\"),
                SecurityIncident.title.like(pattern, escape="\\"),
                SecurityIncident.description.like(pattern, escape="\\"),
                SecurityIncident.source_ip.like(pattern, escape="\\"),
            )
        )
    if conditions:
        statement = statement.where(*conditions)
        count_statement = count_statement.where(*conditions)
    total = int(db.scalar(count_statement) or 0)
    rows = db.scalars(
        statement.order_by(
            SecurityIncident.last_detected.desc(), SecurityIncident.id.desc()
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [security_incident_dict(item, include_audits=False) for item in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, math.ceil(total / page_size)),
    }


@router.get("/incidents/{incident_id}", response_model=SecurityIncidentResponse)
def security_incident_detail(
    incident_id: int,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    return security_incident_dict(_incident_or_404(db, incident_id), include_audits=True)


@router.patch("/incidents/{incident_id}", response_model=SecurityIncidentResponse)
def update_security_incident(
    incident_id: int,
    payload: IncidentStatusUpdateRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    incident = _incident_or_404(db, incident_id)
    if payload.status == "resolved" and incident.detection_state == "active":
        raise HTTPException(
            status_code=409,
            detail=(
                "The incident is still actively detected. Complete containment and wait "
                "for the collector to report a quiet state before resolving it."
            ),
        )
    if incident.status != payload.status:
        previous = incident.status
        incident.status = payload.status
        db.add(
            IncidentAuditHistory(
                incident_id=incident.id,
                action="status_changed",
                previous_value={"status": previous},
                new_value={"status": payload.status},
                performed_by=admin.id,
            )
        )
        db.commit()
        db.refresh(incident)
    return security_incident_dict(incident, include_audits=True)


@router.get("/rules", response_model=list[DetectionRuleResponse])
def list_detection_rules(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict]:
    rules = db.scalars(select(DetectionRule).order_by(DetectionRule.rule_name.asc())).all()
    return [detection_rule_dict(rule) for rule in rules]


@router.patch("/rules/{rule_id}", response_model=DetectionRuleResponse)
async def update_detection_rule(
    rule_id: str,
    payload: DetectionRuleUpdateRequest,
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    rule = db.get(DetectionRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Detection rule not found")
    if (
        rule.rule_type == "sustained_threshold"
        and "sustained_seconds" in payload.model_fields_set
        and payload.sustained_seconds is None
    ):
        raise HTTPException(
            status_code=422,
            detail="sustained_seconds is required for this rule",
        )
    for field_name in payload.model_fields_set:
        setattr(rule, field_name, getattr(payload, field_name))

    request_id = str(uuid4())
    requested_at = utc_now()
    all_rules = db.scalars(select(DetectionRule)).all()
    for item in all_rules:
        item.sync_status = "pending"
        item.pending_request_id = request_id
    db.commit()
    control_payload = rule_sync_payload(db, request_id=request_id, requested_at=requested_at)
    try:
        await request.app.state.iot.publish_security_rules(control_payload)
    except AwsIotError:
        for item in all_rules:
            item.sync_status = "error"
        db.commit()
    db.refresh(rule)
    return detection_rule_dict(rule)


@router.get("/health", response_model=SecurityHealthResponse)
def security_health(
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    stale_seconds = request.app.state.settings.security_collector_stale_seconds
    collectors = db.scalars(
        select(SecurityCollectorState).order_by(
            SecurityCollectorState.last_heartbeat_at.desc()
        )
    ).all()
    serialized = [
        collector_health_dict(collector, stale_seconds=stale_seconds)
        for collector in collectors
    ]
    online = [collector for collector in serialized if collector["online"]]
    if not collectors or not online:
        status = "offline"
    elif len(online) < len(collectors) or any(item["status"] != "running" for item in online):
        status = "degraded"
    else:
        status = "ok"
    return {"status": status, "generated_at": utc_now(), "collectors": serialized}


@websocket_router.websocket("/ws/security")
async def security_websocket(websocket: WebSocket) -> None:
    origin = (websocket.headers.get("origin") or "").rstrip("/")
    allowed_origins = websocket.app.state.settings.frontend_origins
    if origin and origin not in allowed_origins:
        await websocket.close(code=1008, reason="Origin is not allowed")
        return
    user = websocket_user(websocket)
    if user is None or user.role != "admin":
        await websocket.close(code=1008, reason="Admin authentication required")
        return

    manager = websocket.app.state.security_websockets
    await manager.connect(websocket)
    try:
        await websocket.send_json({"type": "security_ready", "data": {"connected": True}})
        while True:
            message = await websocket.receive_text()
            if message == "ping":
                current = websocket_user(websocket)
                if current is None or current.role != "admin":
                    await websocket.close(code=1008, reason="Session expired")
                    return
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)
