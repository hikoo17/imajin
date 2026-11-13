"""Long-running monitor orchestration and incident state persistence."""

from __future__ import annotations

import json
import logging
import os
import queue
import signal
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from .config import MonitorConfig
from .control import run_control_subscriber
from .engine import Incident, RuleEngine
from .publisher import AwsIotPublisher, PublishError
from .sources import start_sources


logger = logging.getLogger(__name__)


class SecurityMonitor:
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
        self.engine = RuleEngine(config.rules)
        self.stop_event = threading.Event()
        self.lines: queue.Queue[tuple[str, str, float]] = queue.Queue(maxsize=10_000)
        self.controls: queue.Queue[bytes] = queue.Queue(maxsize=100)
        self._threads: list[threading.Thread] = []
        self._last_command_signature: tuple[str, str] | None = None
        self._last_state_save = 0.0
        self._next_command_retry = 0.0
        self._next_event_retry = 0.0
        self._pending_events: list[dict[str, Any]] = []
        self._last_control_request_id: str | None = None

    def enqueue(self, source: str, line: str, observed_at: float) -> None:
        if not line:
            return
        try:
            self.lines.put_nowait((source, line, observed_at))
        except queue.Full:
            logger.error("Security event queue is full; dropping one log line")

    def enqueue_control(self, payload: bytes) -> None:
        try:
            self.controls.put_nowait(payload)
        except queue.Full:
            logger.error("Control queue is full; dropping one control message")

    def _load_state(self, now: float) -> int:
        try:
            data = json.loads(self.config.state_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return 0
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not restore monitor state: %s", type(exc).__name__)
            return 0
        if isinstance(data, dict) and isinstance(data.get("last_control_request_id"), str):
            self._last_control_request_id = data["last_control_request_id"]
        records = data.get("incidents") if isinstance(data, dict) else None
        return self.engine.restore(records, now)

    def _save_state(self, now: float, *, force: bool = False) -> None:
        if not force and now - self._last_state_save < 5:
            return
        path = self.config.state_file
        temporary = path.with_suffix(f"{path.suffix}.tmp")
        payload = {
            "version": 1,
            "saved_at": datetime.fromtimestamp(now, timezone.utc).isoformat(),
            "last_control_request_id": self._last_control_request_id,
            "incidents": [incident.to_dict() for incident in self.engine.active_incidents()],
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
            os.chmod(temporary, 0o600)
            os.replace(temporary, path)
            self._last_state_save = now
        except OSError as exc:
            logger.warning("Could not save monitor state: %s", exc)

    def _event_for_incident(
        self,
        incident: Incident,
        *,
        action: str,
        now: float,
    ) -> dict[str, Any]:
        rule = self.engine.rules[incident.rule_id]
        return {
            "event_id": str(uuid4()),
            "incident_id": incident.incident_id,
            "activity": "ABNORMAL",
            "area": rule.area,
            "source": incident.source,
            "event_type": rule.event_type,
            "severity": rule.severity,
            "message": rule.message,
            "source_ip": incident.source_ip,
            "timestamp": datetime.fromtimestamp(now, timezone.utc).isoformat(),
            "action": action,
            "rule_id": rule.rule_id,
            "observed_count": incident.observed_count,
            "active_incidents": len(self.engine.active_incidents()),
        }

    def _normal_event(
        self,
        *,
        action: str,
        now: float,
        message: str,
        source: str = "security-monitor",
        event_type: str = "all_clear",
    ) -> dict[str, Any]:
        return {
            "event_id": str(uuid4()),
            "incident_id": None,
            "activity": "NORMAL",
            "area": self.config.normal_area,
            "source": source,
            "event_type": event_type,
            "severity": "info",
            "message": message,
            "source_ip": None,
            "timestamp": datetime.fromtimestamp(now, timezone.utc).isoformat(),
            "action": action,
            "rule_id": None,
            "observed_count": 0,
            "active_incidents": 0,
        }

    def _publish_event(self, event: dict[str, Any], *, retry: bool = False) -> None:
        try:
            self.publisher.publish_event(event)
        except PublishError:
            logger.exception("Could not publish security event")
            if not retry:
                self._pending_events.append(event)
                self._pending_events = self._pending_events[-100:]

    def _retry_pending_event(self, now: float) -> None:
        if not self._pending_events or now < self._next_event_retry:
            return
        event = self._pending_events[0]
        try:
            self.publisher.publish_event(event)
        except PublishError:
            self._next_event_retry = now + 10
            return
        self._pending_events.pop(0)
        self._next_event_retry = now

    def _desired_command(self) -> tuple[str, str]:
        primary = self.engine.primary_incident()
        if primary is None:
            return "NORMAL", self.config.normal_area
        return "ABNORMAL", self.engine.rules[primary.rule_id].area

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

    def initialize(self, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        restored = self._load_state(now)
        logger.info("Restored %d active security incidents", restored)
        primary = self.engine.primary_incident()
        if primary:
            self._publish_event(self._event_for_incident(primary, action="STATE", now=now))
        else:
            self._publish_event(
                self._normal_event(
                    action="STATE",
                    now=now,
                    message="Security monitor started; no active incidents.",
                )
            )
        self._publish_command_if_changed(now, force=True)
        self._save_state(now, force=True)

    def process_line(self, source: str, line: str, observed_at: float) -> list[Incident]:
        opened = self.engine.process(source, line, observed_at)
        if opened:
            for incident in opened:
                logger.warning(
                    "Opened incident rule=%s area=%s severity=%s",
                    incident.rule_id,
                    self.engine.rules[incident.rule_id].area,
                    self.engine.rules[incident.rule_id].severity,
                )
                self._publish_event(
                    self._event_for_incident(incident, action="OPENED", now=observed_at)
                )
            self._publish_command_if_changed(observed_at)
            self._save_state(observed_at, force=True)
        else:
            self._save_state(observed_at)
        return opened

    def expire_incidents(self, now: float) -> list[Incident]:
        previous_primary = self.engine.primary_incident()
        expired = self.engine.expire(now)
        if not expired:
            return []

        for incident in expired:
            logger.info("Resolved incident rule=%s", incident.rule_id)
        current_primary = self.engine.primary_incident()

        if current_primary is None:
            self._publish_event(
                self._normal_event(
                    action="CLEARED",
                    now=now,
                    message="All configured security incidents have cleared.",
                )
            )
        elif (
            previous_primary is None
            or previous_primary.incident_id != current_primary.incident_id
        ):
            self._publish_event(
                self._event_for_incident(current_primary, action="STATE", now=now)
            )

        self._publish_command_if_changed(now)
        self._save_state(now, force=True)
        return expired

    def process_control(self, payload: bytes, now: float | None = None) -> bool:
        now = self.clock() if now is None else now
        try:
            data = json.loads(payload.decode("utf-8"))
            if not isinstance(data, dict) or data.get("action") != "RESET_DEMO":
                raise ValueError("unsupported action")
            request_id = str(UUID(str(data.get("request_id"))))
            raw_requested_at = data.get("requested_at")
            if not isinstance(raw_requested_at, str):
                raise ValueError("requested_at is required")
            requested_at = datetime.fromisoformat(
                raw_requested_at.replace("Z", "+00:00")
            )
            if requested_at.tzinfo is None:
                raise ValueError("requested_at must include a timezone")
            age = now - requested_at.timestamp()
            if age < -60 or age > 600:
                raise ValueError("control request is stale")
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
            logger.warning("Ignored invalid or stale control request")
            return False

        if request_id == self._last_control_request_id:
            return False

        cleared = self.engine.clear()
        self._last_control_request_id = request_id
        logger.warning("Demo reset cleared %d active incidents", len(cleared))
        self._publish_event(
            self._normal_event(
                action="CLEARED",
                now=now,
                message="Demo incident was reset from the dashboard.",
                source="dashboard",
                event_type="demo_reset",
            )
        )
        self._publish_command_if_changed(now, force=True)
        self._save_state(now, force=True)
        return True

    def run(self) -> None:
        self.initialize()
        self._threads = start_sources(self.config.sources, self.enqueue, self.stop_event)
        control_thread = threading.Thread(
            target=run_control_subscriber,
            args=(self.config.aws, self.enqueue_control, self.stop_event),
            name="security-control",
            daemon=True,
        )
        control_thread.start()
        self._threads.append(control_thread)
        logger.info("Security monitor is running with %d rules", len(self.config.rules))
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
                self.expire_incidents(now)
                self._publish_command_if_changed(now)
                self._retry_pending_event(now)
        finally:
            self.stop_event.set()
            for thread in self._threads:
                thread.join(timeout=3)
            self._save_state(self.clock(), force=True)
            close_publisher = getattr(self.publisher, "close", None)
            if callable(close_publisher):
                close_publisher()
            logger.info("Security monitor stopped")

    def stop(self, *_: object) -> None:
        self.stop_event.set()


def install_signal_handlers(monitor: SecurityMonitor) -> None:
    signal.signal(signal.SIGTERM, monitor.stop)
    signal.signal(signal.SIGINT, monitor.stop)
