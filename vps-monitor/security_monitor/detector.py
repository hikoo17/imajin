"""Deterministic event correlation and configurable threat-detection rules."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from .config import DetectionRuleConfig
from .events import SecurityEvent


SEVERITY_RANK = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}
MAX_ACTIVE_INCIDENTS = 200


@dataclass(slots=True)
class CorrelatedIncident:
    incident_uid: str
    rule_id: str
    correlation_key: str
    incident_type: str
    title: str
    description: str
    severity: str
    area: str
    source: str
    source_ip: str | None
    target_service: str | None
    destination_port: int | None
    first_detected: float
    last_detected: float
    occurrences: int
    evidence: list[dict[str, Any]]
    recommended_action: str
    expires_at: float
    detection_state: str = "active"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def envelope(
        self,
        *,
        collector_id: str,
        action: str,
        active_incidents: int,
        observed_at: float,
    ) -> dict[str, Any]:
        return {
            "schema_version": 2,
            "kind": "incident",
            "collector_id": collector_id,
            "incident_uid": self.incident_uid,
            "rule_id": self.rule_id,
            "incident_type": self.incident_type,
            "title": self.title,
            "description": self.description,
            "severity": self.severity,
            "area": self.area,
            "source": self.source,
            "source_ip": self.source_ip,
            "target_service": self.target_service,
            "destination_port": self.destination_port,
            "occurrences": self.occurrences,
            "detection_state": self.detection_state,
            "first_detected": datetime.fromtimestamp(
                self.first_detected, timezone.utc
            ).isoformat(),
            "last_detected": datetime.fromtimestamp(
                self.last_detected, timezone.utc
            ).isoformat(),
            "evidence": self.evidence[-20:],
            "recommended_action": self.recommended_action,
            "action": action,
            "active_incidents": active_incidents,
            "observed_at": datetime.fromtimestamp(observed_at, timezone.utc).isoformat(),
        }


@dataclass(slots=True)
class IncidentChange:
    action: str
    incident: CorrelatedIncident


class DetectionEngine:
    def __init__(self, rules: tuple[DetectionRuleConfig, ...]) -> None:
        self._base_rules = {rule.rule_id: rule for rule in rules}
        self.rules = dict(self._base_rules)
        self._rules_by_event: dict[str, list[DetectionRuleConfig]] = {}
        self._rebuild_event_index()
        self._windows: dict[tuple[str, str], deque[SecurityEvent]] = defaultdict(deque)
        self._incidents: dict[tuple[str, str], CorrelatedIncident] = {}
        self._seen_order: deque[str] = deque()
        self._seen: set[str] = set()

    def _rebuild_event_index(self) -> None:
        self._rules_by_event.clear()
        for rule in self.rules.values():
            if not rule.enabled:
                continue
            for event_type in rule.event_types:
                self._rules_by_event.setdefault(event_type, []).append(rule)

    def _remember(self, event_uid: str) -> bool:
        if event_uid in self._seen:
            return False
        if len(self._seen_order) >= 10_000:
            oldest = self._seen_order.popleft()
            self._seen.discard(oldest)
        self._seen_order.append(event_uid)
        self._seen.add(event_uid)
        return True

    @staticmethod
    def _group_key(rule: DetectionRuleConfig, event: SecurityEvent) -> str | None:
        if rule.group_by == "global":
            return "global"
        value = event.value(rule.group_by)
        if value is None or value == "":
            return None
        return str(value)[:128]

    @staticmethod
    def _prune(window: deque[SecurityEvent], cutoff: float) -> None:
        while window and window[0].observed_at < cutoff:
            window.popleft()

    @staticmethod
    def _window_seconds(rule: DetectionRuleConfig) -> int:
        if rule.rule_type == "sustained_threshold" and rule.sustained_seconds:
            return max(rule.time_window_seconds, rule.sustained_seconds + 60)
        return rule.time_window_seconds

    @staticmethod
    def _metric_above(rule: DetectionRuleConfig, event: SecurityEvent) -> bool:
        field_name = str(rule.config.get("value_field", "value"))
        value = event.value(field_name)
        return isinstance(value, (int, float)) and not isinstance(value, bool) and value > rule.threshold

    def _qualifies(
        self,
        rule: DetectionRuleConfig,
        event: SecurityEvent,
        window: deque[SecurityEvent],
    ) -> tuple[bool, list[SecurityEvent]]:
        if rule.rule_type == "threshold":
            return len(window) >= rule.threshold, list(window)

        if rule.rule_type == "distinct_threshold":
            assert rule.distinct_by is not None
            evidence = [item for item in window if item.value(rule.distinct_by) is not None]
            distinct = {item.value(rule.distinct_by) for item in evidence}
            return len(distinct) >= rule.threshold, evidence

        if rule.rule_type == "state_change":
            return True, [event]

        if rule.rule_type == "sustained_threshold":
            if not self._metric_above(rule, event):
                window.clear()
                return False, []
            sustained = rule.sustained_seconds or rule.time_window_seconds
            return (
                len(window) >= 2
                and window[-1].observed_at - window[0].observed_at >= sustained,
                list(window),
            )

        if rule.rule_type == "authentication_sequence":
            failure_type = str(rule.config.get("failure_event", "ssh_auth_failed"))
            success_type = str(rule.config.get("success_event", "ssh_auth_success"))
            root_user = str(rule.config.get("root_user", "root"))
            if event.username == root_user:
                return True, [event]
            failures = [item for item in window if item.event_type == failure_type]
            if event.event_type == success_type and len(failures) >= rule.threshold:
                return True, failures + [event]
            return False, []

        return False, []

    def process(self, event: SecurityEvent) -> list[IncidentChange]:
        if not self._remember(event.event_uid):
            return []
        changes: list[IncidentChange] = []
        for rule in self._rules_by_event.get(event.event_type, ()):
            group_key = self._group_key(rule, event)
            if group_key is None:
                continue
            key = (rule.rule_id, group_key)
            window = self._windows[key]
            window.append(event)
            self._prune(window, event.observed_at - self._window_seconds(rule))

            qualifies, evidence_events = self._qualifies(rule, event, window)
            current = self._incidents.get(key)
            contributes = not (
                rule.rule_type == "sustained_threshold"
                and not self._metric_above(rule, event)
            )
            if current is not None:
                if not contributes:
                    continue
                current.last_detected = event.observed_at
                current.expires_at = event.observed_at + rule.cooldown_seconds
                current.occurrences += 1
                current.source_ip = current.source_ip or event.source_ip
                current.target_service = current.target_service or event.target_service
                if rule.rule_type != "distinct_threshold":
                    current.destination_port = current.destination_port or event.destination_port
                current.evidence = (current.evidence + [event.evidence()])[-20:]
                changes.append(IncidentChange("updated", current))
                continue
            if not qualifies:
                continue
            if len(self._incidents) >= MAX_ACTIVE_INCIDENTS:
                continue

            initial_evidence = [item.evidence() for item in evidence_events][-20:]
            incident_severity = rule.severity
            if rule.config.get("use_event_severity") and SEVERITY_RANK.get(
                event.severity, 0
            ) > SEVERITY_RANK.get(incident_severity, 0):
                incident_severity = event.severity
            incident = CorrelatedIncident(
                incident_uid=str(uuid4()),
                rule_id=rule.rule_id,
                correlation_key=group_key,
                incident_type=rule.incident_type,
                title=rule.title,
                description=rule.description,
                severity=incident_severity,
                area=rule.area,
                source=event.source,
                source_ip=event.source_ip,
                target_service=event.target_service,
                destination_port=(
                    None if rule.rule_type == "distinct_threshold" else event.destination_port
                ),
                first_detected=(
                    evidence_events[0].observed_at if evidence_events else event.observed_at
                ),
                last_detected=event.observed_at,
                occurrences=max(1, len(evidence_events)),
                evidence=initial_evidence,
                recommended_action=rule.recommended_action,
                expires_at=event.observed_at + rule.cooldown_seconds,
            )
            self._incidents[key] = incident
            changes.append(IncidentChange("opened", incident))
        return changes

    def expire(self, now: float) -> list[IncidentChange]:
        changes: list[IncidentChange] = []
        for key, incident in list(self._incidents.items()):
            rule = self.rules.get(incident.rule_id)
            if rule is not None and rule.enabled and incident.expires_at > now:
                continue
            incident.detection_state = "quiet"
            changes.append(IncidentChange("quiet", incident))
            self._incidents.pop(key, None)
            self._windows.pop(key, None)
        for key, window in list(self._windows.items()):
            rule = self.rules.get(key[0])
            if rule is None:
                self._windows.pop(key, None)
                continue
            self._prune(window, now - self._window_seconds(rule))
            if not window and key not in self._incidents:
                self._windows.pop(key, None)
        return changes

    def clear(self, now: float) -> list[IncidentChange]:
        changes = []
        for incident in self._incidents.values():
            incident.detection_state = "quiet"
            incident.expires_at = now
            changes.append(IncidentChange("quiet", incident))
        self._incidents.clear()
        self._windows.clear()
        return changes

    def apply_overrides(
        self, overrides: dict[str, dict[str, Any]], now: float
    ) -> list[IncidentChange]:
        updated: dict[str, DetectionRuleConfig] = {}
        for rule_id, base in self._base_rules.items():
            values = overrides.get(rule_id, {})
            updated[rule_id] = replace(
                base,
                enabled=bool(values.get("enabled", base.enabled)),
                threshold=int(values.get("threshold", base.threshold)),
                time_window_seconds=int(
                    values.get("time_window_seconds", base.time_window_seconds)
                ),
                sustained_seconds=(
                    int(values["sustained_seconds"])
                    if values.get("sustained_seconds") is not None
                    else base.sustained_seconds
                ),
                severity=str(values.get("severity", base.severity)),
            )
        self.rules = updated
        self._rebuild_event_index()
        return self.expire(now)

    def active_incidents(self) -> list[CorrelatedIncident]:
        return list(self._incidents.values())

    def primary_incident(self) -> CorrelatedIncident | None:
        if not self._incidents:
            return None
        return max(
            self._incidents.values(),
            key=lambda incident: (
                SEVERITY_RANK.get(incident.severity, 0),
                incident.last_detected,
            ),
        )

    def restore(self, records: object, now: float) -> int:
        if not isinstance(records, list):
            return 0
        restored = 0
        for record in records:
            if not isinstance(record, dict):
                continue
            try:
                incident = CorrelatedIncident(**record)
            except (TypeError, ValueError):
                continue
            rule = self.rules.get(incident.rule_id)
            if (
                rule is None
                or not rule.enabled
                or incident.expires_at <= now
                or incident.detection_state != "active"
            ):
                continue
            self._incidents[(incident.rule_id, incident.correlation_key)] = incident
            restored += 1
        return restored

    def export_windows(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        recent_windows = sorted(
            self._windows.items(),
            key=lambda item: item[1][-1].observed_at if item[1] else 0,
            reverse=True,
        )[:200]
        for (rule_id, correlation_key), window in recent_windows:
            if not window:
                continue
            serialized = []
            for event in list(window)[-200:]:
                item = event.to_dict()
                item["raw_event"] = None
                serialized.append(item)
            records.append(
                {
                    "rule_id": rule_id,
                    "correlation_key": correlation_key,
                    "events": serialized,
                }
            )
        return records

    def restore_windows(self, records: object, now: float) -> int:
        if not isinstance(records, list):
            return 0
        restored = 0
        for record in records:
            if not isinstance(record, dict):
                continue
            rule_id = record.get("rule_id")
            correlation_key = record.get("correlation_key")
            rule = self.rules.get(str(rule_id))
            if rule is None or not rule.enabled or not isinstance(correlation_key, str):
                continue
            raw_events = record.get("events")
            if not isinstance(raw_events, list):
                continue
            events = deque(
                event
                for event in (SecurityEvent.from_dict(item) for item in raw_events[-1_000:])
                if event is not None
                and event.event_type in rule.event_types
                and event.observed_at >= now - self._window_seconds(rule)
            )
            if not events:
                continue
            self._windows[(rule.rule_id, correlation_key[:128])] = events
            for event in events:
                self._remember(event.event_uid)
            restored += len(events)
        return restored

    def rule_snapshot(self) -> list[dict[str, Any]]:
        return [
            {
                "id": rule.rule_id,
                "enabled": rule.enabled,
                "threshold": rule.threshold,
                "time_window_seconds": rule.time_window_seconds,
                "sustained_seconds": rule.sustained_seconds,
                "severity": rule.severity,
            }
            for rule in sorted(self.rules.values(), key=lambda item: item.rule_id)
        ]
