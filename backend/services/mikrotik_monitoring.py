"""Validate, persist, and query read-only MikroTik telemetry."""

from __future__ import annotations

import json
import logging
import math
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database import SessionLocal
from models.monitoring import MikrotikDeviceState, MikrotikMetric


logger = logging.getLogger(__name__)
PERIOD_SECONDS = {
    "1h": 3600,
    "6h": 21600,
    "24h": 86400,
    "7d": 604800,
    "30d": 2592000,
}
BUCKET_SECONDS = {
    "1h": 60,
    "6h": 300,
    "24h": 300,
    "7d": 1800,
    "30d": 7200,
}
METRIC_FIELDS = (
    "cpu_percent",
    "memory_percent",
    "memory_used_bytes",
    "memory_total_bytes",
    "storage_percent",
    "storage_used_bytes",
    "storage_total_bytes",
    "temperature_celsius",
    "uptime_seconds",
    "network_rx_bytes",
    "network_tx_bytes",
    "network_rx_bytes_per_second",
    "network_tx_bytes_per_second",
    "active_connections",
    "connected_devices",
    "running_interfaces",
    "interface_count",
    "interface_errors",
    "interface_drops",
)
AVERAGED_FIELDS = (
    "cpu_percent",
    "memory_percent",
    "storage_percent",
    "temperature_celsius",
    "network_rx_bytes_per_second",
    "network_tx_bytes_per_second",
)
AVERAGED_INTEGER_FIELDS = (
    "active_connections",
    "connected_devices",
    "running_interfaces",
)
PLAINTEXT_SERVICES = {"telnet", "ftp", "www", "api"}


def _utc_naive(value: datetime) -> datetime:
    return (
        value.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0)
        if value.tzinfo
        else value.replace(microsecond=0)
    )


def _utc_aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("MikroTik timestamp must be an ISO string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("MikroTik timestamp must include a timezone")
    return _utc_naive(parsed)


def _text(data: dict[str, Any], name: str, maximum: int) -> str:
    value = data.get(name)
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text")
    value = value.strip()
    if not value or len(value) > maximum or any(ord(character) < 32 for character in value):
        raise ValueError(f"{name} is invalid")
    return value


def _number(
    data: dict[str, Any],
    name: str,
    *,
    maximum: float | None = None,
    optional: bool = False,
) -> float | None:
    value = data.get(name)
    if value is None and optional:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric")
    result = float(value)
    if not math.isfinite(result) or result < 0 or (maximum is not None and result > maximum):
        raise ValueError(f"{name} is outside the supported range")
    return round(result, 3)


def _integer(
    data: dict[str, Any],
    name: str,
    *,
    maximum: int = 2**63 - 1,
) -> int:
    value = data.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= maximum:
        raise ValueError(f"{name} must be a bounded integer")
    return value


def _serialize_metric(metric: MikrotikMetric) -> dict[str, Any]:
    result = {name: getattr(metric, name) for name in METRIC_FIELDS}
    result["timestamp"] = _utc_aware(metric.observed_at).isoformat()
    return result


class MikrotikMonitoringService:
    def __init__(self, *, retention_days: int, stale_seconds: int) -> None:
        self.retention_days = retention_days
        self.stale_seconds = stale_seconds

    def cleanup(self) -> int:
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
            days=self.retention_days
        )
        with SessionLocal() as db:
            result = db.execute(
                delete(MikrotikMetric).where(MikrotikMetric.observed_at < cutoff)
            )
            db.commit()
            return int(result.rowcount or 0)

    def ingest_payload(self, payload: bytes | str) -> bool:
        try:
            raw = payload.decode("utf-8") if isinstance(payload, bytes) else payload
            if len(raw.encode("utf-8")) > 128_000:
                raise ValueError("MikroTik telemetry exceeds the size limit")
            snapshot = json.loads(raw)
            if not isinstance(snapshot, dict):
                raise ValueError("MikroTik telemetry must be an object")
            normalized = self._normalize(snapshot)
            self._persist(normalized)
            return True
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError, OverflowError) as exc:
            logger.warning("Ignored invalid MikroTik telemetry: %s", exc)
            return False

    def _normalize(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        if snapshot.get("schema_version") != 1:
            raise ValueError("MikroTik schema_version is unsupported")
        source_id = snapshot.get("source_id")
        if (
            not isinstance(source_id, str)
            or not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", source_id)
        ):
            raise ValueError("MikroTik source_id is invalid")
        interval_seconds = _integer(
            snapshot, "interval_seconds", maximum=3600
        )
        if interval_seconds < 30:
            raise ValueError("MikroTik interval_seconds must be at least 30")
        raw_device = snapshot.get("device")
        if not isinstance(raw_device, dict):
            raise ValueError("MikroTik device must be an object")
        device = {
            "identity": _text(raw_device, "identity", 128),
            "model": _text(raw_device, "model", 128),
            "routeros_version": _text(raw_device, "routeros_version", 64),
            "architecture": _text(raw_device, "architecture", 32),
            "cpu_count": _integer(raw_device, "cpu_count", maximum=1024),
        }
        if device["cpu_count"] < 1:
            raise ValueError("MikroTik cpu_count must be positive")
        missing = raw_device.get("missing_traffic_interfaces", [])
        if (
            not isinstance(missing, list)
            or len(missing) > 16
            or not all(isinstance(item, str) and 1 <= len(item) <= 64 for item in missing)
        ):
            raise ValueError("missing_traffic_interfaces is invalid")
        device["missing_traffic_interfaces"] = missing

        raw_interfaces = snapshot.get("interfaces")
        if not isinstance(raw_interfaces, list) or len(raw_interfaces) > 128:
            raise ValueError("MikroTik interfaces must be a bounded array")
        interfaces: list[dict[str, Any]] = []
        for item in raw_interfaces:
            if not isinstance(item, dict):
                raise ValueError("MikroTik interface must be an object")
            normalized_interface = {
                "name": _text(item, "name", 64),
                "type": _text(item, "type", 32),
                "running": item.get("running"),
                "disabled": item.get("disabled"),
                "slave": item.get("slave"),
            }
            if not all(
                isinstance(normalized_interface[name], bool)
                for name in ("running", "disabled", "slave")
            ):
                raise ValueError("MikroTik interface state must be boolean")
            for name in (
                "rx_bytes",
                "tx_bytes",
                "rx_packets",
                "tx_packets",
                "rx_drops",
                "tx_drops",
                "tx_queue_drops",
                "rx_errors",
                "tx_errors",
            ):
                normalized_interface[name] = _integer(item, name)
            interfaces.append(normalized_interface)

        raw_services = snapshot.get("services")
        if not isinstance(raw_services, list) or len(raw_services) > 64:
            raise ValueError("MikroTik services must be a bounded array")
        services: list[dict[str, Any]] = []
        for item in raw_services:
            if not isinstance(item, dict) or not isinstance(item.get("disabled"), bool):
                raise ValueError("MikroTik service is invalid")
            services.append(
                {
                    "name": _text(item, "name", 64),
                    "port": _integer(item, "port", maximum=65535),
                    "protocol": _text(item, "protocol", 8),
                    "disabled": item["disabled"],
                }
            )

        raw_samples = snapshot.get("samples")
        if not isinstance(raw_samples, list) or not 1 <= len(raw_samples) <= 120:
            raise ValueError("MikroTik samples must be a non-empty bounded array")
        samples: list[dict[str, Any]] = []
        timestamps: list[datetime] = []
        for item in raw_samples:
            if not isinstance(item, dict):
                raise ValueError("MikroTik sample must be an object")
            observed_at = _timestamp(item.get("timestamp"))
            if timestamps and observed_at <= timestamps[-1]:
                raise ValueError("MikroTik timestamps must be strictly increasing")
            sample = {
                "timestamp": observed_at,
                "cpu_percent": _number(item, "cpu_percent", maximum=100),
                "memory_percent": _number(item, "memory_percent", maximum=100),
                "memory_used_bytes": _integer(item, "memory_used_bytes"),
                "memory_total_bytes": _integer(item, "memory_total_bytes"),
                "storage_percent": _number(item, "storage_percent", maximum=100),
                "storage_used_bytes": _integer(item, "storage_used_bytes"),
                "storage_total_bytes": _integer(item, "storage_total_bytes"),
                "temperature_celsius": _number(
                    item, "temperature_celsius", maximum=250, optional=True
                ),
                "uptime_seconds": _integer(item, "uptime_seconds"),
                "network_rx_bytes": _integer(item, "network_rx_bytes"),
                "network_tx_bytes": _integer(item, "network_tx_bytes"),
                "network_rx_bytes_per_second": None,
                "network_tx_bytes_per_second": None,
                "active_connections": _integer(
                    item, "active_connections", maximum=10_000_000
                ),
                "connected_devices": _integer(
                    item, "connected_devices", maximum=1_000_000
                ),
                "running_interfaces": _integer(
                    item, "running_interfaces", maximum=128
                ),
                "interface_count": _integer(item, "interface_count", maximum=128),
                "interface_errors": _integer(item, "interface_errors"),
                "interface_drops": _integer(item, "interface_drops"),
            }
            if sample["memory_total_bytes"] < 1 or sample["memory_used_bytes"] > sample["memory_total_bytes"]:
                raise ValueError("MikroTik memory counters are inconsistent")
            if sample["storage_total_bytes"] < 1 or sample["storage_used_bytes"] > sample["storage_total_bytes"]:
                raise ValueError("MikroTik storage counters are inconsistent")
            if sample["running_interfaces"] > sample["interface_count"]:
                raise ValueError("MikroTik interface counters are inconsistent")
            samples.append(sample)
            timestamps.append(observed_at)

        generated_at = _timestamp(snapshot.get("generated_at"))
        if generated_at != timestamps[-1]:
            raise ValueError("MikroTik generated_at must match the latest sample")
        return {
            "schema_version": 1,
            "source_id": source_id,
            "interval_seconds": interval_seconds,
            "device": device,
            "interfaces": interfaces,
            "services": services,
            "samples": samples,
        }

    def _persist(self, snapshot: dict[str, Any]) -> None:
        source_id = snapshot["source_id"]
        with SessionLocal() as db:
            previous = db.scalar(
                select(MikrotikMetric)
                .where(MikrotikMetric.source_id == source_id)
                .order_by(MikrotikMetric.observed_at.desc())
                .limit(1)
            )
            previous_values = _serialize_metric(previous) if previous else None
            previous_time = previous.observed_at if previous else None
            latest_seen: datetime | None = None
            for sample in snapshot["samples"]:
                observed_at = sample["timestamp"]
                elapsed = (
                    (observed_at - previous_time).total_seconds()
                    if previous_time is not None
                    else 0
                )
                if previous_values is not None and elapsed > 0:
                    if sample["network_rx_bytes"] >= previous_values["network_rx_bytes"]:
                        sample["network_rx_bytes_per_second"] = round(
                            (sample["network_rx_bytes"] - previous_values["network_rx_bytes"])
                            / elapsed,
                            3,
                        )
                    if sample["network_tx_bytes"] >= previous_values["network_tx_bytes"]:
                        sample["network_tx_bytes_per_second"] = round(
                            (sample["network_tx_bytes"] - previous_values["network_tx_bytes"])
                            / elapsed,
                            3,
                        )
                values = {name: sample[name] for name in METRIC_FIELDS}
                metric = db.scalar(
                    select(MikrotikMetric).where(
                        MikrotikMetric.source_id == source_id,
                        MikrotikMetric.observed_at == observed_at,
                    )
                )
                if metric is None:
                    db.add(
                        MikrotikMetric(
                            source_id=source_id,
                            observed_at=observed_at,
                            **values,
                        )
                    )
                else:
                    for name, value in values.items():
                        setattr(metric, name, value)
                previous_values = {**sample}
                previous_time = observed_at
                latest_seen = observed_at

            if latest_seen is not None:
                state = db.get(MikrotikDeviceState, source_id)
                device = snapshot["device"]
                if state is None:
                    state = MikrotikDeviceState(
                        source_id=source_id,
                        identity=device["identity"],
                        model=device["model"],
                        routeros_version=device["routeros_version"],
                        architecture=device["architecture"],
                        cpu_count=device["cpu_count"],
                        last_seen_at=latest_seen,
                    )
                    db.add(state)
                state.identity = device["identity"]
                state.model = device["model"]
                state.routeros_version = device["routeros_version"]
                state.architecture = device["architecture"]
                state.cpu_count = device["cpu_count"]
                state.schema_version = snapshot["schema_version"]
                state.interval_seconds = snapshot["interval_seconds"]
                state.interfaces = snapshot["interfaces"]
                state.services = snapshot["services"]
                state.missing_traffic_interfaces = device[
                    "missing_traffic_interfaces"
                ]
                state.last_seen_at = max(state.last_seen_at, latest_seen)

            cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
                days=self.retention_days
            )
            db.execute(
                delete(MikrotikMetric).where(MikrotikMetric.observed_at < cutoff)
            )
            db.commit()

    def _state(self, db: Session, source_id: str | None) -> MikrotikDeviceState | None:
        if source_id:
            return db.get(MikrotikDeviceState, source_id)
        return db.scalar(
            select(MikrotikDeviceState)
            .order_by(MikrotikDeviceState.last_seen_at.desc())
            .limit(1)
        )

    def overview(
        self,
        *,
        source_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        observed_now = _utc_naive(now or datetime.now(timezone.utc))
        with SessionLocal() as db:
            state = self._state(db, source_id)
            selected_source = state.source_id if state else source_id
            metric = None
            if selected_source:
                metric = db.scalar(
                    select(MikrotikMetric)
                    .where(MikrotikMetric.source_id == selected_source)
                    .order_by(MikrotikMetric.observed_at.desc())
                    .limit(1)
                )
        if state is None or metric is None:
            return {
                "source_id": selected_source,
                "availability": "unknown",
                "last_seen_at": None,
                "stale_after_seconds": self.stale_seconds,
                "device": None,
                "latest": None,
                "interfaces": [],
                "services": [],
                "configuration_required": True,
                "health": {
                    "status": "unknown",
                    "score": None,
                    "reasons": [
                        {
                            "code": "no_data",
                            "severity": "unknown",
                            "message": "No validated MikroTik sample has been received.",
                        }
                    ],
                },
            }
        stale_after = max(self.stale_seconds, state.interval_seconds * 3)
        age = max(0, (observed_now - state.last_seen_at).total_seconds())
        availability = "online" if age <= stale_after else "stale"
        latest = _serialize_metric(metric)
        services = list(state.services or [])
        return {
            "source_id": state.source_id,
            "availability": availability,
            "last_seen_at": _utc_aware(state.last_seen_at).isoformat(),
            "stale_after_seconds": stale_after,
            "device": {
                "identity": state.identity,
                "model": state.model,
                "routeros_version": state.routeros_version,
                "architecture": state.architecture,
                "cpu_count": state.cpu_count,
                "missing_traffic_interfaces": list(
                    state.missing_traffic_interfaces or []
                ),
            },
            "latest": latest,
            "interfaces": list(state.interfaces or []),
            "services": services,
            "configuration_required": False,
            "health": self._health(
                latest,
                availability=availability,
                age=age,
                stale_after=stale_after,
                services=services,
                missing_interfaces=list(state.missing_traffic_interfaces or []),
            ),
        }

    def _health(
        self,
        sample: dict[str, Any],
        *,
        availability: str,
        age: float,
        stale_after: int,
        services: list[dict[str, Any]],
        missing_interfaces: list[str],
    ) -> dict[str, Any]:
        if availability != "online":
            return {
                "status": "unknown",
                "score": None,
                "reasons": [
                    {
                        "code": "stale_metrics",
                        "severity": "unknown",
                        "message": (
                            f"The latest router sample is {int(age)} seconds old; "
                            f"freshness requires at most {stale_after} seconds."
                        ),
                        "observed": round(age, 1),
                        "threshold": float(stale_after),
                    }
                ],
            }
        reasons: list[dict[str, Any]] = []
        score = 100

        def threshold(
            code: str,
            label: str,
            value: float | None,
            warning: float,
            critical: float,
            warning_penalty: int,
            critical_penalty: int,
            unit: str,
        ) -> None:
            nonlocal score
            if value is None:
                return
            if value >= critical:
                score -= critical_penalty
                reasons.append(
                    {
                        "code": code,
                        "severity": "critical",
                        "message": f"{label} is {value:.1f}{unit} (critical threshold {critical:.1f}{unit}).",
                        "observed": value,
                        "threshold": critical,
                    }
                )
            elif value >= warning:
                score -= warning_penalty
                reasons.append(
                    {
                        "code": code,
                        "severity": "warning",
                        "message": f"{label} is {value:.1f}{unit} (warning threshold {warning:.1f}{unit}).",
                        "observed": value,
                        "threshold": warning,
                    }
                )

        threshold("high_cpu", "Router CPU utilization", sample["cpu_percent"], 80, 95, 10, 25, "%")
        threshold("high_memory", "Router memory utilization", sample["memory_percent"], 80, 95, 10, 25, "%")
        threshold("high_storage", "Router storage utilization", sample["storage_percent"], 85, 95, 10, 25, "%")
        threshold("high_temperature", "Router temperature", sample.get("temperature_celsius"), 70, 85, 10, 25, "°C")
        if sample["running_interfaces"] == 0:
            score -= 40
            reasons.append(
                {
                    "code": "no_running_interfaces",
                    "severity": "critical",
                    "message": "No running network interface was reported.",
                    "observed": 0,
                    "threshold": 1,
                }
            )
        if missing_interfaces:
            score -= 10
            reasons.append(
                {
                    "code": "traffic_interface_missing",
                    "severity": "warning",
                    "message": "One or more configured traffic interfaces are missing.",
                }
            )
        enabled_plaintext = sorted(
            service["name"]
            for service in services
            if not service["disabled"] and service["name"] in PLAINTEXT_SERVICES
        )
        if enabled_plaintext:
            score -= min(20, len(enabled_plaintext) * 5)
            reasons.append(
                {
                    "code": "plaintext_management_enabled",
                    "severity": "warning",
                    "message": (
                        "Plaintext management services are enabled: "
                        + ", ".join(enabled_plaintext)
                        + ". Reachability still depends on firewall rules."
                    ),
                }
            )
        score = max(0, score)
        if any(item["severity"] == "critical" for item in reasons) or score < 50:
            status = "critical"
        elif reasons:
            status = "degraded"
        else:
            status = "healthy"
        return {"status": status, "score": score, "reasons": reasons}

    def metrics(
        self,
        *,
        period: str,
        source_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        if period not in PERIOD_SECONDS:
            raise ValueError("Unsupported MikroTik metric period")
        end = _utc_naive(now or datetime.now(timezone.utc))
        start = end - timedelta(seconds=PERIOD_SECONDS[period])
        bucket_seconds = BUCKET_SECONDS[period]
        with SessionLocal() as db:
            state = self._state(db, source_id)
            selected_source = state.source_id if state else source_id
            records = []
            if selected_source:
                records = list(
                    db.scalars(
                        select(MikrotikMetric)
                        .where(
                            MikrotikMetric.source_id == selected_source,
                            MikrotikMetric.observed_at >= start,
                            MikrotikMetric.observed_at <= end,
                        )
                        .order_by(MikrotikMetric.observed_at.asc())
                    )
                )
        samples = [_serialize_metric(item) for item in records]
        aggregated = bucket_seconds > 60
        samples = (
            self._aggregate(samples, bucket_seconds)
            if aggregated
            else [{**item, "sample_count": 1} for item in samples]
        )
        return {
            "source_id": selected_source,
            "period": period,
            "start": _utc_aware(start).isoformat(),
            "end": _utc_aware(end).isoformat(),
            "bucket_seconds": bucket_seconds,
            "aggregated": aggregated,
            "samples": samples,
        }

    @staticmethod
    def _aggregate(samples: list[dict[str, Any]], seconds: int) -> list[dict[str, Any]]:
        buckets: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for sample in samples:
            timestamp = datetime.fromisoformat(sample["timestamp"].replace("Z", "+00:00"))
            buckets[int(timestamp.timestamp()) // seconds].append(sample)
        result: list[dict[str, Any]] = []
        for key in sorted(buckets):
            members = buckets[key]
            item = dict(members[-1])
            item["sample_count"] = len(members)
            for field in AVERAGED_FIELDS:
                values = [float(member[field]) for member in members if member.get(field) is not None]
                item[field] = round(sum(values) / len(values), 3) if values else None
            for field in AVERAGED_INTEGER_FIELDS:
                values = [int(member[field]) for member in members if member.get(field) is not None]
                item[field] = round(sum(values) / len(values)) if values else 0
            result.append(item)
        return result
