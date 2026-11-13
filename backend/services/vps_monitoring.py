"""Persist validated VPS telemetry and provide deterministic health/history views."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from database import SessionLocal
from models.monitoring import VpsHostState, VpsMetric


PERIOD_SECONDS = {
    "1h": 60 * 60,
    "6h": 6 * 60 * 60,
    "24h": 24 * 60 * 60,
    "7d": 7 * 24 * 60 * 60,
    "30d": 30 * 24 * 60 * 60,
}
BUCKET_SECONDS = {
    "1h": 300,
    "6h": 300,
    "24h": 300,
    "7d": 900,
    "30d": 3600,
}
AVERAGED_FIELDS = (
    "cpu_percent",
    "memory_percent",
    "swap_percent",
    "disk_percent",
    "disk_read_bytes_per_second",
    "disk_write_bytes_per_second",
    "load_1",
    "load_5",
    "load_15",
    "network_rx_bytes_per_second",
    "network_tx_bytes_per_second",
)
METRIC_FIELDS = (
    "cpu_percent",
    "cpu_count",
    "cpu_per_core_percent",
    "memory_percent",
    "memory_total_bytes",
    "memory_used_bytes",
    "memory_available_bytes",
    "memory_cached_bytes",
    "memory_buffers_bytes",
    "swap_percent",
    "swap_total_bytes",
    "swap_used_bytes",
    "disk_percent",
    "disk_total_bytes",
    "disk_used_bytes",
    "disk_available_bytes",
    "disk_read_bytes",
    "disk_write_bytes",
    "disk_read_bytes_per_second",
    "disk_write_bytes_per_second",
    "disk_read_operations",
    "disk_write_operations",
    "load_1",
    "load_5",
    "load_15",
    "network_rx_bytes",
    "network_tx_bytes",
    "network_rx_bytes_per_second",
    "network_tx_bytes_per_second",
    "uptime_seconds",
    "process_count",
)


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(microsecond=0)
    return value.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0)


def _utc_aware(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _parse_timestamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("VPS metric timestamp must be a string")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("VPS metric timestamp must include a timezone")
    return _utc_naive(parsed)


def _serialize_metric(metric: VpsMetric) -> dict[str, Any]:
    result = {name: getattr(metric, name) for name in METRIC_FIELDS}
    result["timestamp"] = _utc_aware(metric.observed_at).isoformat()
    result["cpu_per_core_percent"] = list(metric.cpu_per_core_percent or [])
    return result


class VpsMonitoringService:
    def __init__(self, *, retention_days: int, stale_seconds: int) -> None:
        self.retention_days = retention_days
        self.stale_seconds = stale_seconds

    def cleanup(self) -> int:
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
            days=self.retention_days
        )
        with SessionLocal() as db:
            result = db.execute(delete(VpsMetric).where(VpsMetric.observed_at < cutoff))
            db.commit()
            return int(result.rowcount or 0)

    def ingest(self, snapshot: dict[str, Any]) -> None:
        source_id = str(snapshot.get("source_id") or "vps")
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", source_id):
            raise ValueError("VPS metric source_id is invalid")
        history = snapshot.get("history")
        if not isinstance(history, list) or not history:
            return
        interval_seconds = int(snapshot.get("interval_seconds") or 300)
        schema_version = int(snapshot.get("schema_version") or 1)
        host_data = snapshot.get("host") if isinstance(snapshot.get("host"), dict) else {}
        filesystems = snapshot.get("filesystems") if isinstance(snapshot.get("filesystems"), list) else []
        interfaces = (
            snapshot.get("network_interfaces")
            if isinstance(snapshot.get("network_interfaces"), list)
            else []
        )

        with SessionLocal() as db:
            latest_seen: datetime | None = None
            for sample in history:
                if not isinstance(sample, dict):
                    continue
                observed_at = _parse_timestamp(sample.get("timestamp"))
                latest_seen = observed_at if latest_seen is None else max(latest_seen, observed_at)
                metric = db.scalar(
                    select(VpsMetric).where(
                        VpsMetric.source_id == source_id,
                        VpsMetric.observed_at == observed_at,
                    )
                )
                values = {name: sample.get(name) for name in METRIC_FIELDS}
                values["cpu_per_core_percent"] = list(
                    sample.get("cpu_per_core_percent") or []
                )
                if metric is None:
                    metric = VpsMetric(
                        source_id=source_id,
                        observed_at=observed_at,
                        **values,
                    )
                    db.add(metric)
                else:
                    for name, value in values.items():
                        setattr(metric, name, value)

            if latest_seen is not None:
                state = db.get(VpsHostState, source_id)
                if state is None:
                    state = VpsHostState(source_id=source_id, last_seen_at=latest_seen)
                    db.add(state)
                state.last_seen_at = max(state.last_seen_at, latest_seen)
                state.schema_version = schema_version
                state.interval_seconds = interval_seconds
                for name in (
                    "hostname",
                    "ip_address",
                    "os_name",
                    "os_version",
                    "kernel_version",
                    "architecture",
                ):
                    value = host_data.get(name)
                    if value is not None:
                        setattr(state, name, value)
                state.filesystems = filesystems
                state.network_interfaces = interfaces

            cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
                days=self.retention_days
            )
            db.execute(delete(VpsMetric).where(VpsMetric.observed_at < cutoff))
            db.commit()

    def _select_state(
        self,
        db: Session,
        source_id: str | None,
    ) -> VpsHostState | None:
        if source_id:
            return db.get(VpsHostState, source_id)
        return db.scalar(
            select(VpsHostState).order_by(VpsHostState.last_seen_at.desc()).limit(1)
        )

    def overview(
        self,
        *,
        source_id: str | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        observed_now = _utc_naive(now or datetime.now(timezone.utc))
        with SessionLocal() as db:
            state = self._select_state(db, source_id)
            selected_source = state.source_id if state else source_id
            metric = None
            if selected_source:
                metric = db.scalar(
                    select(VpsMetric)
                    .where(VpsMetric.source_id == selected_source)
                    .order_by(VpsMetric.observed_at.desc())
                    .limit(1)
                )

            if state is None and metric is None:
                return {
                    "source_id": selected_source,
                    "availability": "unknown",
                    "last_seen_at": None,
                    "stale_after_seconds": self.stale_seconds,
                    "host": {},
                    "latest": None,
                    "filesystems": [],
                    "network_interfaces": [],
                    "health": {
                        "status": "unknown",
                        "score": None,
                        "reasons": [
                            {
                                "code": "no_data",
                                "severity": "unknown",
                                "message": "No validated VPS metric sample has been received.",
                            }
                        ],
                    },
                }

            last_seen = state.last_seen_at if state else metric.observed_at
            stale_after = max(
                self.stale_seconds,
                (state.interval_seconds * 3) if state else self.stale_seconds,
            )
            age_seconds = max(0, (observed_now - last_seen).total_seconds())
            availability = "online" if age_seconds <= stale_after else "stale"
            latest = _serialize_metric(metric) if metric else None
            health = self._health(latest, availability, age_seconds, stale_after)
            return {
                "source_id": selected_source,
                "availability": availability,
                "last_seen_at": _utc_aware(last_seen).isoformat(),
                "stale_after_seconds": stale_after,
                "host": {
                    "hostname": state.hostname if state else None,
                    "ip_address": state.ip_address if state else None,
                    "os_name": state.os_name if state else None,
                    "os_version": state.os_version if state else None,
                    "kernel_version": state.kernel_version if state else None,
                    "architecture": state.architecture if state else None,
                },
                "latest": latest,
                "filesystems": list(state.filesystems or []) if state else [],
                "network_interfaces": (
                    list(state.network_interfaces or []) if state else []
                ),
                "health": health,
            }

    def _health(
        self,
        sample: dict[str, Any] | None,
        availability: str,
        age_seconds: float,
        stale_after: int,
    ) -> dict[str, Any]:
        if not sample or availability != "online":
            return {
                "status": "unknown",
                "score": None,
                "reasons": [
                    {
                        "code": "stale_metrics",
                        "severity": "unknown",
                        "message": (
                            f"The latest collector sample is {int(age_seconds)} seconds old; "
                            f"freshness requires at most {stale_after} seconds."
                        ),
                        "observed": round(age_seconds, 1),
                        "threshold": float(stale_after),
                    }
                ],
            }

        reasons: list[dict[str, Any]] = []
        score = 100

        def evaluate(
            code: str,
            label: str,
            value: float | None,
            warning: float,
            critical: float,
            warning_penalty: int,
            critical_penalty: int,
            unit: str = "%",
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
                        "observed": round(value, 3),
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
                        "observed": round(value, 3),
                        "threshold": warning,
                    }
                )

        evaluate("high_cpu", "CPU utilization", sample.get("cpu_percent"), 80, 95, 10, 25)
        evaluate("high_memory", "Memory utilization", sample.get("memory_percent"), 80, 95, 10, 25)
        evaluate("high_disk", "Root disk utilization", sample.get("disk_percent"), 85, 95, 15, 30)
        evaluate("high_swap", "Swap utilization", sample.get("swap_percent"), 50, 80, 5, 15)
        cpu_count = max(1, int(sample.get("cpu_count") or 1))
        load_per_cpu = float(sample.get("load_1") or 0) / cpu_count
        evaluate("high_load", "1-minute load per CPU", load_per_cpu, 1, 2, 10, 20, "")

        score = max(0, score)
        if any(reason["severity"] == "critical" for reason in reasons) or score < 50:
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
            raise ValueError("Unsupported VPS metric period")
        end = _utc_naive(now or datetime.now(timezone.utc))
        start = end - timedelta(seconds=PERIOD_SECONDS[period])
        bucket_seconds = BUCKET_SECONDS[period]
        with SessionLocal() as db:
            state = self._select_state(db, source_id)
            selected_source = state.source_id if state else source_id
            records: list[VpsMetric] = []
            if selected_source:
                records = list(
                    db.scalars(
                        select(VpsMetric)
                        .where(
                            VpsMetric.source_id == selected_source,
                            VpsMetric.observed_at >= start,
                            VpsMetric.observed_at <= end,
                        )
                        .order_by(VpsMetric.observed_at.asc())
                    )
                )

        samples = [_serialize_metric(record) for record in records]
        should_aggregate = bucket_seconds > 300
        if should_aggregate:
            samples = self._aggregate(samples, bucket_seconds)
        else:
            samples = [{**sample, "sample_count": 1} for sample in samples]
        return {
            "source_id": selected_source,
            "period": period,
            "start": _utc_aware(start).isoformat(),
            "end": _utc_aware(end).isoformat(),
            "bucket_seconds": bucket_seconds,
            "aggregated": should_aggregate,
            "samples": samples,
        }

    @staticmethod
    def _aggregate(samples: list[dict[str, Any]], bucket_seconds: int) -> list[dict[str, Any]]:
        buckets: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for sample in samples:
            timestamp = datetime.fromisoformat(sample["timestamp"].replace("Z", "+00:00"))
            key = int(timestamp.timestamp()) // bucket_seconds
            buckets[key].append(sample)

        aggregated: list[dict[str, Any]] = []
        for key in sorted(buckets):
            members = buckets[key]
            result = dict(members[-1])
            result["sample_count"] = len(members)
            for field in AVERAGED_FIELDS:
                values = [float(item[field]) for item in members if item.get(field) is not None]
                result[field] = round(sum(values) / len(values), 3) if values else None
            core_count = max((len(item.get("cpu_per_core_percent") or []) for item in members), default=0)
            per_core: list[float] = []
            for index in range(core_count):
                values = [
                    float(item["cpu_per_core_percent"][index])
                    for item in members
                    if len(item.get("cpu_per_core_percent") or []) > index
                ]
                per_core.append(round(sum(values) / len(values), 3))
            result["cpu_per_core_percent"] = per_core
            aggregated.append(result)
        return aggregated
