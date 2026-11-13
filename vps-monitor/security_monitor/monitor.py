"""Production VPS collector orchestration for normalized security telemetry."""

from __future__ import annotations

import json
import logging
import os
import queue
import signal
import threading
import time
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from .config import MonitorConfig
from .control import run_control_subscriber
from .detector import DetectionEngine, IncidentChange
from .events import EventParser, SecurityEvent
from .host import HostMonitor
from .publisher import AwsIotPublisher, PublishError
from .sources import start_sources


logger = logging.getLogger(__name__)
COLLECTOR_VERSION = "2.0.0"


class VpsSecurityMonitor:
    def __init__(
        self,
        config: MonitorConfig,
        publisher: AwsIotPublisher,
        *,
        clock: Any = time.time,
    ) -> None:
        self.config = config
        self.publisher = publisher
        self.clock = clock
        self.parser = EventParser(config.rules)
        self.engine = DetectionEngine(config.detection_rules)
        self.host = HostMonitor(config.host_monitor)
        self.stop_event = threading.Event()
        self.lines: queue.Queue[tuple[str, str, float]] = queue.Queue(maxsize=10_000)
        self.controls: queue.Queue[bytes] = queue.Queue(maxsize=100)
        self._threads: list[threading.Thread] = []
        self._last_command_signature: tuple[str, str] | None = None
        self._last_state_save = 0.0
        self._next_publish_retry = 0.0
        self._next_command_retry = 0.0
        self._pending: list[dict[str, Any]] = []
        self._dropped_lines = 0
        self._dropped_publications = 0
        self._started_at = self.clock()
        self._next_host_poll = 0.0
        self._next_heartbeat = 0.0
        self._snapshot: dict[str, Any] = {}
        self._overrides: dict[str, dict[str, Any]] = {}
        self._last_control_request_id: str | None = None
        self._last_rule_request_id: str | None = None
        self._last_rule_requested_at = 0.0

    def enqueue(self, source: str, line: str, observed_at: float) -> None:
        if not line:
            return
        try:
            self.lines.put_nowait((source, line, observed_at))
        except queue.Full:
            self._dropped_lines += 1
            logger.error("Security event queue is full; dropping one log line")

    def enqueue_control(self, payload: bytes) -> None:
        try:
            self.controls.put_nowait(payload)
        except queue.Full:
            logger.error("Control queue is full; dropping one control message")

    def _load_state(self, now: float) -> int:
        try:
            if self.config.state_file.stat().st_size > 2_000_000:
                raise ValueError("state file is unexpectedly large")
            data = json.loads(self.config.state_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return 0
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            logger.warning("Could not restore monitor state: %s", type(exc).__name__)
            return 0
        if not isinstance(data, dict):
            return 0
        overrides = data.get("rule_overrides")
        if isinstance(overrides, dict):
            self._overrides = {
                str(key): dict(value)
                for key, value in overrides.items()
                if isinstance(value, dict)
            }
            self.engine.apply_overrides(self._overrides, now)
        self.engine.restore_windows(data.get("windows"), now)
        self.host.restore(data.get("host"))
        pending = data.get("pending")
        if isinstance(pending, list):
            self._pending = [
                item
                for item in pending[-100:]
                if isinstance(item, dict)
                and isinstance(item.get("payload"), dict)
                and isinstance(item.get("retain", False), bool)
            ]
        for name in ("last_control_request_id", "last_rule_request_id"):
            value = data.get(name)
            if isinstance(value, str):
                setattr(self, f"_{name}", value)
        try:
            self._last_rule_requested_at = float(data.get("last_rule_requested_at", 0))
        except (TypeError, ValueError):
            self._last_rule_requested_at = 0.0
        return self.engine.restore(data.get("incidents"), now)

    def _save_state(self, now: float, *, force: bool = False) -> None:
        if not force and now - self._last_state_save < 5:
            return
        path = self.config.state_file
        temporary = path.with_suffix(f"{path.suffix}.tmp")
        payload = {
            "version": 2,
            "saved_at": datetime.fromtimestamp(now, timezone.utc).isoformat(),
            "last_control_request_id": self._last_control_request_id,
            "last_rule_request_id": self._last_rule_request_id,
            "last_rule_requested_at": self._last_rule_requested_at,
            "rule_overrides": self._overrides,
            "incidents": [item.to_dict() for item in self.engine.active_incidents()],
            "windows": self.engine.export_windows(),
            "host": self.host.export_state(),
            "pending": self._pending[-100:],
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(
                json.dumps(payload, separators=(",", ":"), ensure_ascii=True),
                encoding="utf-8",
            )
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
            self._last_state_save = now
        except OSError as exc:
            logger.warning("Could not save monitor state: %s", exc)

    def _publish_security(
        self,
        payload: dict[str, Any],
        *,
        retain: bool = False,
        queue_on_failure: bool = True,
    ) -> bool:
        if queue_on_failure and self._pending:
            self._queue_pending(payload, retain=retain)
            return False
        try:
            self.publisher.publish_security(payload, retain=retain)
            return True
        except PublishError:
            logger.exception("Could not publish security telemetry kind=%s", payload.get("kind"))
            if queue_on_failure:
                self._queue_pending(payload, retain=retain)
                self._next_publish_retry = self.clock() + 10
            return False

    def _queue_pending(self, payload: dict[str, Any], *, retain: bool) -> None:
        self._pending.append({"payload": payload, "retain": retain})
        if len(self._pending) > 100:
            self._pending.pop(0)
            self._dropped_publications += 1
        while self._pending and len(
            json.dumps(
                self._pending,
                separators=(",", ":"),
                ensure_ascii=True,
            ).encode("utf-8")
        ) > 750_000:
            self._pending.pop(0)
            self._dropped_publications += 1

    def _retry_pending(self, now: float) -> None:
        if not self._pending or now < self._next_publish_retry:
            return
        item = self._pending[0]
        try:
            self.publisher.publish_security(item["payload"], retain=item.get("retain", False))
        except PublishError:
            self._next_publish_retry = now + 10
            return
        self._pending.pop(0)
        self._next_publish_retry = now

    def _publish_changes(self, changes: list[IncidentChange], now: float) -> None:
        active_count = len(self.engine.active_incidents())
        for change in changes:
            self._publish_security(
                change.incident.envelope(
                    collector_id=self.config.collector_id,
                    action=change.action,
                    active_incidents=active_count,
                    observed_at=now,
                )
            )

    def process_event(self, event: SecurityEvent) -> list[IncidentChange]:
        changes = self.engine.process(event)
        primary_change = next(
            (change for change in changes if change.action in {"opened", "updated"}),
            None,
        )
        if event.persist or changes:
            if primary_change:
                event.classification = "suspicious"
                event.severity = primary_change.incident.severity
            self._publish_security(
                event.envelope(
                    collector_id=self.config.collector_id,
                    incident_uid=(
                        primary_change.incident.incident_uid if primary_change else None
                    ),
                    rule_id=(primary_change.incident.rule_id if primary_change else None),
                    action=(primary_change.action if primary_change else "observed"),
                )
            )
        if changes:
            self._publish_changes(changes, event.observed_at)
            for change in changes:
                if change.action == "opened":
                    logger.warning(
                        "Opened incident rule=%s severity=%s key=%s",
                        change.incident.rule_id,
                        change.incident.severity,
                        change.incident.correlation_key,
                    )
            self._publish_command_if_changed(event.observed_at)
            self._save_state(event.observed_at, force=True)
        else:
            self._save_state(event.observed_at)
        return changes

    def process_line(self, source: str, line: str, observed_at: float) -> list[IncidentChange]:
        changes: list[IncidentChange] = []
        for event in self.parser.parse(source, line, observed_at):
            changes.extend(self.process_event(event))
        return changes

    def expire_incidents(self, now: float) -> list[IncidentChange]:
        changes = self.engine.expire(now)
        if changes:
            self._publish_changes(changes, now)
            self._publish_command_if_changed(now)
            self._save_state(now, force=True)
        return changes

    def _desired_command(self) -> tuple[str, str]:
        primary = self.engine.primary_incident()
        if primary is None:
            return "NORMAL", self.config.normal_area
        return "ABNORMAL", primary.area

    def _publish_command_if_changed(self, now: float, *, force: bool = False) -> None:
        signature = self._desired_command()
        if not force and signature == self._last_command_signature:
            return
        if now < self._next_command_retry:
            return
        try:
            self.publisher.publish_activity(*signature)
        except PublishError:
            logger.exception("Could not publish aggregate activity state")
            self._next_command_retry = now + 10
            return
        self._last_command_signature = signature
        self._next_command_retry = now

    def _poll_host(self, now: float) -> None:
        if not self.config.host_monitor.enabled:
            return
        events, snapshot = self.host.poll(now)
        self._snapshot = snapshot
        for event in events:
            self.process_event(event)
        self._next_host_poll = now + self.config.host_monitor.interval_seconds

    def _health_payload(self, now: float) -> dict[str, Any]:
        source_threads = {thread.name: thread.is_alive() for thread in self._threads}
        sources = [
            {
                "id": source.source_id,
                "type": source.source_type,
                "running": source_threads.get(f"source-{source.source_id}", False),
            }
            for source in self.config.sources
        ]
        capabilities = {
            **self.host.capabilities,
            "journal_collection": any(
                source.source_type in {"journal", "journal_or_file"}
                for source in self.config.sources
            ),
            "file_collection": any(
                source.source_type in {"file", "journal_or_file"}
                for source in self.config.sources
            ),
            "rule_updates": True,
        }
        return {
            "schema_version": 2,
            "kind": "health",
            "collector_id": self.config.collector_id,
            "status": "running",
            "version": COLLECTOR_VERSION,
            "started_at": datetime.fromtimestamp(
                self._started_at, timezone.utc
            ).isoformat(),
            "observed_at": datetime.fromtimestamp(now, timezone.utc).isoformat(),
            "sources": sources,
            "capabilities": capabilities,
            "snapshot": self._snapshot,
            "diagnostics": {
                **self.host.diagnostics,
                "pending_publications": len(self._pending),
                "dropped_log_lines": self._dropped_lines,
                "dropped_publications": self._dropped_publications,
            },
        }

    def publish_health(self, now: float) -> None:
        self._publish_security(
            self._health_payload(now),
            retain=True,
            queue_on_failure=False,
        )
        self._next_heartbeat = now + self.config.host_monitor.heartbeat_seconds

    @staticmethod
    def _control_timestamp(data: dict[str, Any], now: float) -> float:
        raw = data.get("requested_at")
        if not isinstance(raw, str) or len(raw) > 40:
            raise ValueError("requested_at is required")
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("requested_at must include a timezone")
        timestamp = parsed.timestamp()
        if timestamp > now + 60:
            raise ValueError("control request is from the future")
        return timestamp

    def _sync_rules(self, data: dict[str, Any], now: float) -> bool:
        request_id = str(UUID(str(data.get("request_id"))))
        requested_at = self._control_timestamp(data, now)
        if request_id == self._last_rule_request_id:
            self._publish_rule_ack(request_id, now)
            return False
        if requested_at < self._last_rule_requested_at:
            return False
        raw_rules = data.get("rules")
        if not isinstance(raw_rules, list) or not 1 <= len(raw_rules) <= 100:
            raise ValueError("rules must be a bounded array")
        overrides: dict[str, dict[str, Any]] = {}
        for item in raw_rules:
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                raise ValueError("rule update is invalid")
            rule_id = item["id"]
            if rule_id not in self.engine.rules:
                continue
            enabled = item.get("enabled")
            threshold = item.get("threshold")
            window = item.get("time_window_seconds")
            sustained = item.get("sustained_seconds")
            severity = item.get("severity")
            if not isinstance(enabled, bool):
                raise ValueError("rule enabled must be boolean")
            if isinstance(threshold, bool) or not isinstance(threshold, int) or not 1 <= threshold <= 100_000:
                raise ValueError("rule threshold is invalid")
            if isinstance(window, bool) or not isinstance(window, int) or not 10 <= window <= 86_400:
                raise ValueError("rule window is invalid")
            if sustained is not None and (
                isinstance(sustained, bool)
                or not isinstance(sustained, int)
                or not 10 <= sustained <= 86_400
            ):
                raise ValueError("rule sustained period is invalid")
            if severity not in {"info", "low", "medium", "high", "critical"}:
                raise ValueError("rule severity is invalid")
            overrides[rule_id] = {
                "enabled": enabled,
                "threshold": threshold,
                "time_window_seconds": window,
                "sustained_seconds": sustained,
                "severity": severity,
            }
        if not overrides:
            raise ValueError("rule update contains no supported rules")
        self._overrides = overrides
        changes = self.engine.apply_overrides(overrides, now)
        self._last_rule_request_id = request_id
        self._last_rule_requested_at = requested_at
        if changes:
            self._publish_changes(changes, now)
            self._publish_command_if_changed(now)
        self._save_state(now, force=True)
        self._publish_rule_ack(request_id, now)
        logger.info("Applied %d detection rule updates", len(overrides))
        return True

    def _publish_rule_ack(self, request_id: str, now: float) -> None:
        self._publish_security(
            {
                "schema_version": 2,
                "kind": "rule_ack",
                "collector_id": self.config.collector_id,
                "request_id": request_id,
                "observed_at": datetime.fromtimestamp(now, timezone.utc).isoformat(),
                "rules": self.engine.rule_snapshot(),
            }
        )

    def process_control(self, payload: bytes, now: float | None = None) -> bool:
        now = self.clock() if now is None else now
        try:
            data = json.loads(payload.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("control payload must be an object")
            action = data.get("action")
            if action == "SYNC_RULES":
                return self._sync_rules(data, now)
            if action != "RESET_DEMO":
                raise ValueError("unsupported action")
            request_id = str(UUID(str(data.get("request_id"))))
            requested_at = self._control_timestamp(data, now)
            if now - requested_at > 600:
                raise ValueError("demo reset is stale")
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            logger.warning("Ignored invalid security control request")
            return False
        if request_id == self._last_control_request_id:
            return False
        changes = self.engine.clear(now)
        self._last_control_request_id = request_id
        self._publish_changes(changes, now)
        self._publish_command_if_changed(now, force=True)
        self._save_state(now, force=True)
        logger.warning("Demo reset cleared %d active incidents", len(changes))
        return True

    def initialize(self, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        restored = self._load_state(now)
        logger.info("Restored %d active security incidents", restored)
        if self.config.host_monitor.enabled:
            self._poll_host(now)
        for incident in self.engine.active_incidents():
            self._publish_security(
                incident.envelope(
                    collector_id=self.config.collector_id,
                    action="state",
                    active_incidents=len(self.engine.active_incidents()),
                    observed_at=now,
                )
            )
        self._publish_command_if_changed(now, force=True)
        self._save_state(now, force=True)

    def run(self) -> None:
        self.initialize()
        self._threads = start_sources(
            self.config.sources,
            self.enqueue,
            self.stop_event,
            cursor_dir=self.config.cursor_dir,
        )
        control_thread = threading.Thread(
            target=run_control_subscriber,
            args=(self.config.aws, self.enqueue_control, self.stop_event),
            name="security-control",
            daemon=True,
        )
        control_thread.start()
        self._threads.append(control_thread)
        now = self.clock()
        self.publish_health(now)
        logger.info(
            "Security monitor is running with %d parsers and %d detection rules",
            len(self.config.rules),
            len(self.config.detection_rules),
        )
        try:
            while not self.stop_event.is_set():
                try:
                    while True:
                        self.process_control(self.controls.get_nowait())
                except queue.Empty:
                    pass
                try:
                    source, line, observed_at = self.lines.get(timeout=1)
                    self.process_line(source, line, observed_at)
                except queue.Empty:
                    pass
                now = self.clock()
                if now >= self._next_host_poll:
                    self._poll_host(now)
                self.expire_incidents(now)
                self._publish_command_if_changed(now)
                self._retry_pending(now)
                if now >= self._next_heartbeat:
                    self.publish_health(now)
                self._save_state(now)
        finally:
            self.stop_event.set()
            for thread in self._threads:
                thread.join(timeout=3)
            self._save_state(self.clock(), force=True)
            self.publisher.close()
            logger.info("Security monitor stopped")

    def stop(self, *_: object) -> None:
        self.stop_event.set()


def install_signal_handlers(monitor: VpsSecurityMonitor) -> None:
    signal.signal(signal.SIGTERM, monitor.stop)
    signal.signal(signal.SIGINT, monitor.stop)
