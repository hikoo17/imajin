"""Security telemetry validation, persistence, and retention."""

from __future__ import annotations

import ipaddress
import json
import logging
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import SessionLocal
from models.security import (
    DetectionRule,
    SecurityCollectorState,
    SecurityEvent,
    SecurityIncident,
)


logger = logging.getLogger(__name__)
IDENTIFIER = re.compile(r"^[A-Za-z0-9._:@-]+$")
SEVERITIES = {"info", "low", "medium", "high", "critical"}
EVENT_ACTIONS = {
    "observed",
    "opened",
    "triggered",
    "updated",
    "quiet",
    "cleared",
    "state",
}
CLASSIFICATIONS = {"observed", "suspicious", "anomaly", "threat", "state"}
SECRET_PATTERN = re.compile(
    r"(?i)\b(password|passwd|token|secret|api[_-]?key)\s*[=:]\s*([^\s,;]+)"
)
AUTHORIZATION_PATTERN = re.compile(r"(?i)\bauthorization\s*[=:]\s*[^\r\n]+")
SENSITIVE_JSON_KEYS = {
    "authorization",
    "password",
    "passwd",
    "token",
    "secret",
    "api_key",
    "apikey",
    "private_key",
}


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _text(
    value: object,
    name: str,
    *,
    maximum: int,
    required: bool = True,
    identifier: bool = False,
) -> str | None:
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string")
    normalized = value.strip()
    if (required and not normalized) or len(normalized) > maximum:
        raise ValueError(f"{name} is outside the supported length")
    if any(ord(character) < 32 for character in normalized):
        raise ValueError(f"{name} contains a control character")
    if identifier and normalized and not IDENTIFIER.fullmatch(normalized):
        raise ValueError(f"{name} contains unsupported characters")
    return normalized or None


def _timestamp(value: object, name: str) -> datetime:
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError(f"{name} must be an ISO timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"{name} must include a timezone")
    result = parsed.astimezone(UTC).replace(tzinfo=None)
    if result > utc_now() + timedelta(minutes=5):
        raise ValueError(f"{name} is too far in the future")
    return result


def _optional_ip(value: object) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError("source_ip must be a string or null")
    return str(ipaddress.ip_address(value.strip()))


def _optional_port(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65_535:
        raise ValueError("destination_port must be between 1 and 65535")
    return value


def _integer(value: object, name: str, *, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"{name} is outside the supported range")
    return value


def _json_object(value: object, name: str, *, maximum_bytes: int) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    sanitized = _redact_json(value)
    try:
        encoded = json.dumps(sanitized, ensure_ascii=True, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must contain JSON values") from exc
    if len(encoded.encode("utf-8")) > maximum_bytes:
        raise ValueError(f"{name} is too large")
    return sanitized


def _redact_json(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(key)[:128]: (
                "[REDACTED]"
                if str(key).lower().replace("-", "_") in SENSITIVE_JSON_KEYS
                else _redact_json(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_json(item) for item in value]
    if isinstance(value, str):
        clean = AUTHORIZATION_PATTERN.sub("authorization=[REDACTED]", value)
        return SECRET_PATTERN.sub(lambda match: f"{match.group(1)}=[REDACTED]", clean)
    return value


def _json_list(value: object, name: str, *, maximum_items: int, maximum_bytes: int) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > maximum_items:
        raise ValueError(f"{name} must be a bounded array")
    sanitized = _redact_json(value)
    try:
        encoded = json.dumps(sanitized, ensure_ascii=True, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must contain JSON values") from exc
    if len(encoded.encode("utf-8")) > maximum_bytes:
        raise ValueError(f"{name} is too large")
    return sanitized


def redact_raw_event(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("raw_event must be a string or null")
    clean = "".join(character if ord(character) >= 32 or character == "\t" else " " for character in value)
    clean = AUTHORIZATION_PATTERN.sub("authorization=[REDACTED]", clean)
    clean = SECRET_PATTERN.sub(lambda match: f"{match.group(1)}=[REDACTED]", clean)
    return clean.strip()[:4_096] or None


class SecurityIngestionService:
    """Persist validated collector envelopes received through AWS IoT."""

    def __init__(self, *, event_retention_days: int = 30, raw_retention_days: int = 7) -> None:
        self.event_retention_days = event_retention_days
        self.raw_retention_days = raw_retention_days
        self._last_cleanup = time.monotonic()

    def ingest(self, payload: dict[str, Any]) -> list[dict[str, Any]] | None:
        try:
            if time.monotonic() - self._last_cleanup >= 3_600:
                cleanup_security_data(
                    event_retention_days=self.event_retention_days,
                    raw_retention_days=self.raw_retention_days,
                )
                self._last_cleanup = time.monotonic()
            if payload.get("schema_version") == 2:
                return self._ingest_v2(payload)
            return self._ingest_legacy(payload)
        except (TypeError, ValueError, IntegrityError) as exc:
            logger.warning("Rejected security telemetry: %s", exc)
            return None
        except Exception:
            logger.exception("Could not persist security telemetry")
            return None

    def _ingest_v2(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        kind = _text(payload.get("kind"), "kind", maximum=32, identifier=True)
        if kind == "event":
            message = self._store_event(payload)
        elif kind == "incident":
            message = self._store_incident(payload)
        elif kind == "health":
            message = self._store_health(payload)
        elif kind == "rule_ack":
            message = self._store_rule_ack(payload)
        else:
            raise ValueError("unsupported security telemetry kind")
        return [message] if message else []

    def _store_event(self, data: dict[str, Any]) -> dict[str, Any] | None:
        event_uid = _text(data.get("event_uid"), "event_uid", maximum=64, identifier=True)
        collector_id = _text(
            data.get("collector_id"), "collector_id", maximum=64, identifier=True
        )
        event_type = _text(data.get("event_type"), "event_type", maximum=64, identifier=True)
        source = _text(data.get("source"), "source", maximum=64, identifier=True)
        severity = _text(data.get("severity"), "severity", maximum=8)
        classification = _text(data.get("classification"), "classification", maximum=32)
        action = _text(data.get("action", "observed"), "action", maximum=24)
        if severity not in SEVERITIES:
            raise ValueError("invalid security event severity")
        if classification not in CLASSIFICATIONS:
            raise ValueError("invalid security event classification")
        if action.lower() not in EVENT_ACTIONS:
            raise ValueError("invalid security event action")

        record = SecurityEvent(
            event_uid=event_uid,
            collector_id=collector_id,
            incident_uid=_text(
                data.get("incident_uid"),
                "incident_uid",
                maximum=64,
                required=False,
                identifier=True,
            ),
            rule_id=_text(
                data.get("rule_id"), "rule_id", maximum=64, required=False, identifier=True
            ),
            event_type=event_type,
            source=source,
            source_ip=_optional_ip(data.get("source_ip")),
            username=_text(data.get("username"), "username", maximum=128, required=False),
            destination_port=_optional_port(data.get("destination_port")),
            protocol=_text(
                data.get("protocol"), "protocol", maximum=16, required=False, identifier=True
            ),
            target_service=_text(
                data.get("target_service"),
                "target_service",
                maximum=64,
                required=False,
                identifier=True,
            ),
            severity=severity,
            classification=classification,
            action=action.lower(),
            description=_text(data.get("description"), "description", maximum=500),
            raw_event=redact_raw_event(data.get("raw_event")),
            event_metadata=_json_object(data.get("metadata"), "metadata", maximum_bytes=16_384),
            observed_at=_timestamp(data.get("observed_at"), "observed_at"),
        )
        with SessionLocal() as db:
            if db.scalar(select(SecurityEvent.id).where(SecurityEvent.event_uid == event_uid)):
                return None
            db.add(record)
            collector = db.get(SecurityCollectorState, collector_id)
            if collector is not None:
                collector.last_event_at = record.observed_at
            db.commit()
            db.refresh(record)
            return {
                "type": "security_event",
                "data": security_event_dict(record, include_raw=False),
            }

    def _store_incident(self, data: dict[str, Any]) -> dict[str, Any]:
        incident_uid = _text(
            data.get("incident_uid"), "incident_uid", maximum=64, identifier=True
        )
        collector_id = _text(
            data.get("collector_id"), "collector_id", maximum=64, identifier=True
        )
        rule_id = _text(data.get("rule_id"), "rule_id", maximum=64, identifier=True)
        severity = _text(data.get("severity"), "severity", maximum=8)
        detection_state = _text(
            data.get("detection_state", "active"), "detection_state", maximum=16
        )
        action = _text(data.get("action"), "action", maximum=16)
        if severity not in SEVERITIES:
            raise ValueError("invalid incident severity")
        if detection_state not in {"active", "quiet"}:
            raise ValueError("invalid incident detection state")
        if action.lower() not in {"opened", "updated", "quiet", "state"}:
            raise ValueError("invalid incident action")

        normalized = {
            "collector_id": collector_id,
            "rule_id": rule_id,
            "incident_type": _text(
                data.get("incident_type"), "incident_type", maximum=64, identifier=True
            ),
            "title": _text(data.get("title"), "title", maximum=200),
            "description": _text(data.get("description"), "description", maximum=4_000),
            "severity": severity,
            "source_ip": _optional_ip(data.get("source_ip")),
            "target_service": _text(
                data.get("target_service"),
                "target_service",
                maximum=64,
                required=False,
                identifier=True,
            ),
            "destination_port": _optional_port(data.get("destination_port")),
            "occurrences": _integer(
                data.get("occurrences"), "occurrences", minimum=1, maximum=10_000_000
            ),
            "detection_state": detection_state,
            "first_detected": _timestamp(data.get("first_detected"), "first_detected"),
            "last_detected": _timestamp(data.get("last_detected"), "last_detected"),
            "evidence": _json_list(
                data.get("evidence"), "evidence", maximum_items=50, maximum_bytes=64_000
            ),
            "recommended_action": _text(
                data.get("recommended_action"), "recommended_action", maximum=4_000
            ),
        }
        if normalized["last_detected"] < normalized["first_detected"]:
            raise ValueError("last_detected cannot precede first_detected")

        with SessionLocal() as db:
            incident = db.scalar(
                select(SecurityIncident).where(SecurityIncident.incident_uid == incident_uid)
            )
            created = incident is None
            if incident is None:
                incident = SecurityIncident(
                    incident_uid=incident_uid,
                    status="new",
                    **normalized,
                )
                db.add(incident)
            else:
                for name, value in normalized.items():
                    setattr(incident, name, value)

            rule = db.get(DetectionRule, rule_id)
            if rule is not None:
                rule.last_detected_at = normalized["last_detected"]
                if action.lower() == "opened" and created:
                    rule.triggered_count += 1
            db.commit()
            db.refresh(incident)
            return {
                "type": "security_incident",
                "action": action.lower(),
                "data": security_incident_dict(incident, include_audits=False),
            }

    def _store_health(self, data: dict[str, Any]) -> dict[str, Any]:
        collector_id = _text(
            data.get("collector_id"), "collector_id", maximum=64, identifier=True
        )
        heartbeat = _timestamp(data.get("observed_at"), "observed_at")
        status = _text(data.get("status"), "status", maximum=24, identifier=True)
        sources = _json_list(data.get("sources"), "sources", maximum_items=100, maximum_bytes=16_384)
        capabilities = _json_object(
            data.get("capabilities"), "capabilities", maximum_bytes=16_384
        )
        snapshot = _json_object(data.get("snapshot"), "snapshot", maximum_bytes=96_000)
        diagnostics = _json_object(
            data.get("diagnostics"), "diagnostics", maximum_bytes=16_384
        )
        started_at = (
            _timestamp(data.get("started_at"), "started_at")
            if data.get("started_at") is not None
            else None
        )
        with SessionLocal() as db:
            collector = db.get(SecurityCollectorState, collector_id)
            if collector is None:
                collector = SecurityCollectorState(
                    collector_id=collector_id,
                    status=status,
                    last_heartbeat_at=heartbeat,
                )
                db.add(collector)
            collector.status = status
            collector.version = _text(
                data.get("version"), "version", maximum=32, required=False, identifier=True
            )
            collector.started_at = started_at
            collector.last_heartbeat_at = heartbeat
            collector.sources = sources
            collector.capabilities = capabilities
            collector.snapshot = snapshot
            collector.diagnostics = diagnostics
            db.commit()
            db.refresh(collector)
            return {"type": "collector_health", "data": collector_health_dict(collector)}

    def _store_rule_ack(self, data: dict[str, Any]) -> dict[str, Any]:
        collector_id = _text(
            data.get("collector_id"), "collector_id", maximum=64, identifier=True
        )
        request_id = _text(
            data.get("request_id"), "request_id", maximum=64, identifier=True
        )
        applied_at = _timestamp(data.get("observed_at"), "observed_at")
        applied_rules = _json_list(
            data.get("rules"), "rules", maximum_items=100, maximum_bytes=32_768
        )
        by_id = {
            item.get("id"): item
            for item in applied_rules
            if isinstance(item, dict) and isinstance(item.get("id"), str)
        }
        with SessionLocal() as db:
            rules = db.scalars(select(DetectionRule)).all()
            for rule in rules:
                applied = by_id.get(rule.id)
                if applied is not None:
                    rule.collector_config = applied
                if rule.pending_request_id == request_id:
                    rule.sync_status = "synced"
                    rule.pending_request_id = None
                    rule.last_synced_at = applied_at
            db.commit()
        return {
            "type": "rule_sync",
            "data": {
                "collector_id": collector_id,
                "request_id": request_id,
                "status": "synced",
                "observed_at": applied_at.isoformat(),
            },
        }

    def _ingest_legacy(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        """Keep accepting the original alert payload while collectors are upgraded."""
        if not isinstance(data, dict) or "event_id" not in data:
            raise ValueError("security telemetry must use schema version 2")
        activity = _text(data.get("activity"), "activity", maximum=8)
        severity = _text(data.get("severity"), "severity", maximum=8)
        if activity not in {"NORMAL", "ABNORMAL"} or severity not in SEVERITIES:
            raise ValueError("invalid legacy security event")
        observed = _timestamp(data.get("timestamp"), "timestamp")
        event_uid = _text(data.get("event_id"), "event_id", maximum=64, identifier=True)
        incident_uid = _text(
            data.get("incident_id"),
            "incident_id",
            maximum=64,
            required=False,
            identifier=True,
        )
        event_payload = {
            "schema_version": 2,
            "kind": "event",
            "event_uid": event_uid,
            "collector_id": "legacy-vps-monitor",
            "incident_uid": incident_uid,
            "rule_id": data.get("rule_id"),
            "event_type": data.get("event_type"),
            "source": data.get("source"),
            "source_ip": data.get("source_ip"),
            "username": None,
            "destination_port": None,
            "protocol": None,
            "target_service": None,
            "severity": severity,
            "classification": "suspicious" if activity == "ABNORMAL" else "state",
            "action": str(data.get("action", "STATE")).lower(),
            "description": data.get("message"),
            "raw_event": None,
            "metadata": {"area": data.get("area"), "legacy": True},
            "observed_at": observed.replace(tzinfo=UTC).isoformat(),
        }
        messages: list[dict[str, Any]] = []
        stored = self._store_event(event_payload)
        if stored:
            messages.append(stored)
        if activity == "ABNORMAL" and incident_uid:
            incident_payload = {
                "schema_version": 2,
                "kind": "incident",
                "incident_uid": incident_uid,
                "collector_id": "legacy-vps-monitor",
                "rule_id": data.get("rule_id") or "legacy-alert",
                "incident_type": data.get("event_type"),
                "title": data.get("message"),
                "description": data.get("message"),
                "severity": severity,
                "source_ip": data.get("source_ip"),
                "target_service": None,
                "destination_port": None,
                "occurrences": max(1, int(data.get("observed_count") or 1)),
                "detection_state": "active",
                "first_detected": observed.replace(tzinfo=UTC).isoformat(),
                "last_detected": observed.replace(tzinfo=UTC).isoformat(),
                "evidence": [{"event_uid": event_uid, "observed_at": event_payload["observed_at"]}],
                "recommended_action": "Review the supporting system logs and verify whether the activity is expected.",
                "action": str(data.get("action", "OPENED")).lower(),
            }
            messages.append(self._store_incident(incident_payload))
        return messages


def cleanup_security_data(*, event_retention_days: int, raw_retention_days: int) -> None:
    now = utc_now()
    with SessionLocal() as db:
        db.execute(
            update(SecurityEvent)
            .where(
                SecurityEvent.observed_at < now - timedelta(days=raw_retention_days),
                SecurityEvent.raw_event.is_not(None),
            )
            .values(raw_event=None)
        )
        db.execute(
            delete(SecurityEvent).where(
                SecurityEvent.observed_at < now - timedelta(days=event_retention_days)
            )
        )
        db.commit()


def security_event_dict(event: SecurityEvent, *, include_raw: bool) -> dict[str, Any]:
    result = {
        "id": event.id,
        "event_uid": event.event_uid,
        "collector_id": event.collector_id,
        "incident_uid": event.incident_uid,
        "rule_id": event.rule_id,
        "event_type": event.event_type,
        "source": event.source,
        "source_ip": event.source_ip,
        "username": event.username,
        "destination_port": event.destination_port,
        "protocol": event.protocol,
        "target_service": event.target_service,
        "severity": event.severity,
        "classification": event.classification,
        "action": event.action,
        "description": event.description,
        "metadata": event.event_metadata or {},
        "observed_at": event.observed_at,
        "received_at": event.received_at,
    }
    if include_raw:
        result["raw_event"] = event.raw_event
    return result


def security_incident_dict(
    incident: SecurityIncident, *, include_audits: bool
) -> dict[str, Any]:
    result = {
        "id": incident.id,
        "incident_uid": incident.incident_uid,
        "collector_id": incident.collector_id,
        "rule_id": incident.rule_id,
        "incident_type": incident.incident_type,
        "title": incident.title,
        "description": incident.description,
        "severity": incident.severity,
        "source_ip": incident.source_ip,
        "target_service": incident.target_service,
        "destination_port": incident.destination_port,
        "occurrences": incident.occurrences,
        "status": incident.status,
        "detection_state": incident.detection_state,
        "first_detected": incident.first_detected,
        "last_detected": incident.last_detected,
        "evidence": incident.evidence or [],
        "recommended_action": incident.recommended_action,
        "created_at": incident.created_at,
        "updated_at": incident.updated_at,
    }
    if include_audits:
        result["audits"] = [
            {
                "id": audit.id,
                "action": audit.action,
                "previous_value": audit.previous_value,
                "new_value": audit.new_value,
                "performed_by": audit.performed_by,
                "created_at": audit.created_at,
            }
            for audit in incident.audits
        ]
    return result


def detection_rule_dict(rule: DetectionRule) -> dict[str, Any]:
    return {
        "id": rule.id,
        "rule_name": rule.rule_name,
        "rule_type": rule.rule_type,
        "description": rule.description,
        "enabled": rule.enabled,
        "threshold": rule.threshold,
        "time_window_seconds": rule.time_window_seconds,
        "sustained_seconds": rule.sustained_seconds,
        "severity": rule.severity,
        "recommended_action": rule.recommended_action,
        "config": rule.rule_config or {},
        "sync_status": rule.sync_status,
        "triggered_count": rule.triggered_count,
        "last_detected_at": rule.last_detected_at,
        "last_synced_at": rule.last_synced_at,
        "updated_at": rule.updated_at,
    }


def collector_health_dict(
    collector: SecurityCollectorState, *, stale_seconds: int | None = None
) -> dict[str, Any]:
    online = True
    if stale_seconds is not None:
        online = collector.last_heartbeat_at >= utc_now() - timedelta(seconds=stale_seconds)
    return {
        "collector_id": collector.collector_id,
        "status": collector.status,
        "version": collector.version,
        "started_at": collector.started_at,
        "last_heartbeat_at": collector.last_heartbeat_at,
        "last_event_at": collector.last_event_at,
        "online": online,
        "sources": collector.sources or [],
        "capabilities": collector.capabilities or {},
        "snapshot": collector.snapshot or {},
        "diagnostics": collector.diagnostics or {},
    }


def rule_sync_payload(db: Session, *, request_id: str, requested_at: datetime) -> dict[str, Any]:
    rules = db.scalars(select(DetectionRule).order_by(DetectionRule.id.asc())).all()
    return {
        "schema_version": 2,
        "action": "SYNC_RULES",
        "request_id": request_id,
        "requested_at": requested_at.replace(tzinfo=UTC).isoformat(),
        "rules": [
            {
                "id": rule.id,
                "enabled": rule.enabled,
                "threshold": rule.threshold,
                "time_window_seconds": rule.time_window_seconds,
                "sustained_seconds": rule.sustained_seconds,
                "severity": rule.severity,
            }
            for rule in rules
        ],
    }
