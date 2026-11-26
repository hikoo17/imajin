"""Normalized security events and safe regex-based log parsing."""

from __future__ import annotations

import hashlib
import ipaddress
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from .config import RuleConfig


SECRET_PATTERN = re.compile(
    r"(?i)\b(password|passwd|token|secret|api[_-]?key)\s*[=:]\s*([^\s,;]+)"
)
AUTHORIZATION_PATTERN = re.compile(r"(?i)\bauthorization\s*[=:]\s*[^\r\n]+")


def redact_log_line(line: str) -> str:
    clean = line.replace("\x00", "")[:4_096]
    clean = AUTHORIZATION_PATTERN.sub("authorization=[REDACTED]", clean)
    return SECRET_PATTERN.sub(lambda match: f"{match.group(1)}=[REDACTED]", clean)


@dataclass(slots=True)
class SecurityEvent:
    event_uid: str
    event_type: str
    source: str
    severity: str
    classification: str
    description: str
    observed_at: float
    source_ip: str | None = None
    username: str | None = None
    destination_port: int | None = None
    protocol: str | None = None
    target_service: str | None = None
    raw_event: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    persist: bool = True

    def value(self, field_name: str) -> Any:
        if field_name in {
            "event_uid",
            "event_type",
            "source",
            "severity",
            "classification",
            "description",
            "observed_at",
            "source_ip",
            "username",
            "destination_port",
            "protocol",
            "target_service",
            "raw_event",
            "persist",
        }:
            return getattr(self, field_name)
        return self.metadata.get(field_name)

    def evidence(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "event_uid": self.event_uid,
            "event_type": self.event_type,
            "observed_at": datetime.fromtimestamp(
                self.observed_at, timezone.utc
            ).isoformat(),
            "description": self.description,
        }
        for name in (
            "source_ip",
            "username",
            "destination_port",
            "protocol",
            "target_service",
        ):
            value = getattr(self, name)
            if value is not None:
                result[name] = value
        evidence_metadata = {
            key: value
            for key, value in self.metadata.items()
            if key
            in {
                "auth_method",
                "value",
                "distinct_count",
                "top_processes",
                "router_id",
                "router_time",
                "topics",
                "firewall_action",
                "log_prefix",
                "source_port",
                "destination_ip",
                "input_interface",
            }
        }
        if evidence_metadata:
            result["metadata"] = evidence_metadata
        return result

    def envelope(
        self,
        *,
        collector_id: str,
        incident_uid: str | None = None,
        rule_id: str | None = None,
        action: str = "observed",
    ) -> dict[str, Any]:
        return {
            "schema_version": 2,
            "kind": "event",
            "event_uid": self.event_uid,
            "collector_id": collector_id,
            "incident_uid": incident_uid,
            "rule_id": rule_id,
            "event_type": self.event_type,
            "source": self.source,
            "source_ip": self.source_ip,
            "username": self.username,
            "destination_port": self.destination_port,
            "protocol": self.protocol,
            "target_service": self.target_service,
            "severity": self.severity,
            "classification": self.classification,
            "action": action,
            "description": self.description,
            "raw_event": self.raw_event,
            "metadata": self.metadata,
            "observed_at": datetime.fromtimestamp(
                self.observed_at, timezone.utc
            ).isoformat(),
        }

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: object) -> "SecurityEvent | None":
        if not isinstance(value, dict):
            return None
        try:
            return cls(**value)
        except (TypeError, ValueError):
            return None


def event_uid(*parts: object) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(str(part).encode("utf-8", errors="replace"))
        digest.update(b"\0")
    return digest.hexdigest()


class EventParser:
    def __init__(self, rules: tuple[RuleConfig, ...]) -> None:
        self._rules_by_source: dict[str, list[tuple[RuleConfig, re.Pattern[str]]]] = {}
        for rule in rules:
            compiled = re.compile(
                rule.pattern,
                re.IGNORECASE if rule.ignore_case else 0,
            )
            for source in rule.sources:
                self._rules_by_source.setdefault(source, []).append((rule, compiled))

    @staticmethod
    def _ip(value: str | None) -> str | None:
        if not value:
            return None
        try:
            return str(ipaddress.ip_address(value.strip().strip("[]")))
        except ValueError:
            return None

    @staticmethod
    def _port(value: str | None) -> int | None:
        if not value:
            return None
        try:
            port = int(value)
        except ValueError:
            return None
        return port if 1 <= port <= 65_535 else None

    def parse(self, source: str, line: str, observed_at: float) -> list[SecurityEvent]:
        events: list[SecurityEvent] = []
        safe_line = redact_log_line(line)
        for rule, compiled in self._rules_by_source.get(source, ()):
            match = compiled.search(line)
            if not match:
                continue
            groups = {
                key: value.strip()[:256]
                for key, value in match.groupdict().items()
                if isinstance(value, str) and value.strip()
            }
            source_ip = self._ip(groups.get("source_ip"))
            destination_port = self._port(groups.get("destination_port"))
            username = groups.get("username")
            protocol = groups.get("protocol")
            target_service = groups.get("target_service")
            if rule.event_type.startswith("ssh_") and not target_service:
                target_service = "ssh"
            metadata = {
                "parser_id": rule.rule_id,
                **{
                    key: value
                    for key, value in groups.items()
                    if key
                    not in {
                        "source_ip",
                        "username",
                        "destination_port",
                        "protocol",
                        "target_service",
                    }
                },
            }
            events.append(
                SecurityEvent(
                    event_uid=event_uid(
                        rule.rule_id,
                        source,
                        f"{observed_at:.6f}",
                        safe_line,
                    ),
                    event_type=rule.event_type,
                    source=source,
                    severity=rule.severity,
                    classification=rule.classification,
                    description=rule.message,
                    observed_at=observed_at,
                    source_ip=source_ip,
                    username=username[:128] if username else None,
                    destination_port=destination_port,
                    protocol=protocol.lower()[:16] if protocol else None,
                    target_service=target_service[:64] if target_service else None,
                    raw_event=safe_line,
                    metadata=metadata,
                )
            )
        return events
