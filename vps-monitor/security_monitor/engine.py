"""Threshold/window rule engine with incident aggregation."""

from __future__ import annotations

import ipaddress
import re
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from typing import Any
from uuid import uuid4

from .config import RuleConfig


SEVERITY_RANK = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


@dataclass(slots=True)
class Incident:
    incident_id: str
    rule_id: str
    group_key: str
    source: str
    source_ip: str | None
    first_seen: float
    last_seen: float
    expires_at: float
    observed_count: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class RuleEngine:
    def __init__(self, rules: tuple[RuleConfig, ...]) -> None:
        self.rules = {rule.rule_id: rule for rule in rules}
        self._compiled = {
            rule.rule_id: re.compile(
                rule.pattern,
                re.IGNORECASE if rule.ignore_case else 0,
            )
            for rule in rules
        }
        self._rules_by_source: dict[str, list[RuleConfig]] = defaultdict(list)
        for rule in rules:
            for source in rule.sources:
                self._rules_by_source[source].append(rule)
        self._windows: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._incidents: dict[tuple[str, str], Incident] = {}

    @staticmethod
    def _source_ip(match: re.Match[str]) -> str | None:
        raw = match.groupdict().get("source_ip")
        if not raw:
            return None
        try:
            return str(ipaddress.ip_address(raw.strip("[]")))
        except ValueError:
            return None

    def process(self, source: str, line: str, now: float) -> list[Incident]:
        opened: list[Incident] = []
        for rule in self._rules_by_source.get(source, ()):
            match = self._compiled[rule.rule_id].search(line)
            if not match:
                continue

            if rule.group_by:
                raw_group = match.groupdict().get(rule.group_by)
                if not raw_group:
                    continue
                group_key = raw_group.strip("[]")[:128]
            else:
                group_key = "global"

            key = (rule.rule_id, group_key)
            window = self._windows[key]
            window.append(now)
            cutoff = now - rule.window_seconds
            while window and window[0] < cutoff:
                window.popleft()

            current = self._incidents.get(key)
            if current:
                current.last_seen = now
                current.expires_at = now + rule.cooldown_seconds
                current.observed_count += 1
                continue

            if len(window) < rule.threshold:
                continue

            incident = Incident(
                incident_id=str(uuid4()),
                rule_id=rule.rule_id,
                group_key=group_key,
                source=source,
                source_ip=self._source_ip(match),
                first_seen=window[0],
                last_seen=now,
                expires_at=now + rule.cooldown_seconds,
                observed_count=len(window),
            )
            self._incidents[key] = incident
            opened.append(incident)
        return opened

    def expire(self, now: float) -> list[Incident]:
        expired: list[Incident] = []
        for key, incident in list(self._incidents.items()):
            if incident.expires_at > now:
                continue
            expired.append(incident)
            self._incidents.pop(key, None)
            self._windows.pop(key, None)
        return expired

    def active_incidents(self) -> list[Incident]:
        return list(self._incidents.values())

    def clear(self) -> list[Incident]:
        cleared = list(self._incidents.values())
        self._incidents.clear()
        self._windows.clear()
        return cleared

    def primary_incident(self) -> Incident | None:
        if not self._incidents:
            return None
        return max(
            self._incidents.values(),
            key=lambda incident: (
                SEVERITY_RANK[self.rules[incident.rule_id].severity],
                incident.last_seen,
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
                incident = Incident(
                    incident_id=str(record["incident_id"]),
                    rule_id=str(record["rule_id"]),
                    group_key=str(record["group_key"]),
                    source=str(record["source"]),
                    source_ip=(
                        str(ipaddress.ip_address(record["source_ip"]))
                        if record.get("source_ip")
                        else None
                    ),
                    first_seen=float(record["first_seen"]),
                    last_seen=float(record["last_seen"]),
                    expires_at=float(record["expires_at"]),
                    observed_count=int(record["observed_count"]),
                )
            except (KeyError, TypeError, ValueError):
                continue
            if (
                incident.rule_id not in self.rules
                or not incident.incident_id
                or not incident.group_key
                or incident.expires_at <= now
                or incident.observed_count < 1
            ):
                continue
            key = (incident.rule_id, incident.group_key)
            self._incidents[key] = incident
            restored += 1
        return restored
