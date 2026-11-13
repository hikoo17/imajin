"""AWS IoT command publishing and device-status subscription service."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import math
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from config import Settings


logger = logging.getLogger(__name__)

DEVICE_STATES = {"ON", "OFF"}
DEVICE_CONNECTIONS = {"online", "offline"}
ACTIVITY_STATES = {"NORMAL", "ABNORMAL"}
MAX_AREA_LENGTH = 32
SECURITY_SEVERITIES = {"info", "low", "medium", "high", "critical"}
SECURITY_ACTIONS = {"OPENED", "STATE", "CLEARED"}
StatusCallback = Callable[[dict[str, Any]], None]
MetricsCallback = Callable[[dict[str, Any]], None]
MetricsSnapshotCallback = Callable[[dict[str, Any]], None]
SecurityCallback = Callable[[dict[str, Any]], bool]
MikrotikCallback = Callable[[bytes | str], bool]


class AwsIotError(Exception):
    """Base class for safe, classified AWS IoT errors."""


class AwsIotNotConfiguredError(AwsIotError):
    pass


class AwsIotRealtimeUnavailableError(AwsIotError):
    pass


class AwsIotDeviceOfflineError(AwsIotError):
    pass


class AwsIotRateLimitError(AwsIotError):
    def __init__(self, retry_after: float) -> None:
        self.retry_after = max(retry_after, 0.1)
        super().__init__("IoT commands are being sent too quickly")


class AwsIotPublishError(AwsIotError):
    pass


class AwsIotService:
    """Own the backend's AWS identities, MQTT connection, and latest device state."""

    def __init__(
        self,
        settings: Settings,
        on_status: StatusCallback | None = None,
        on_metrics: MetricsCallback | None = None,
        on_metrics_snapshot: MetricsSnapshotCallback | None = None,
        on_security: SecurityCallback | None = None,
        on_mikrotik_metrics: MikrotikCallback | None = None,
    ) -> None:
        self.settings = settings
        self._on_status = on_status
        self._on_metrics = on_metrics
        self._on_metrics_snapshot = on_metrics_snapshot
        self._on_security = on_security
        self._on_mikrotik_metrics = on_mikrotik_metrics
        self._state_lock = threading.RLock()
        self._publish_lock = asyncio.Lock()
        self._mqtt_connection: Any = None
        self._mqtt_credentials_provider: Any = None
        self._publish_client: Any = None
        self._supervisor_task: asyncio.Task | None = None
        self._stop_event: asyncio.Event | None = None
        self._last_publish_at = 0.0
        self._latest_status: dict[str, Any] = {
            "device": "esp8266",
            "connection": "unknown",
            "buzzer": "UNKNOWN",
            "led": "UNKNOWN",
            "red_led": "UNKNOWN",
            "green_led": "UNKNOWN",
            "activity": "UNKNOWN",
            "area": None,
            "alert": False,
            "security_event": None,
            "last_updated": None,
            "mqtt_connection": "not_configured",
            "version": 0,
        }
        self._metrics_history: deque[dict[str, Any]] = deque(
            maxlen=settings.aws_iot_metrics_history_limit
        )
        self._metrics_source_id = "vps"
        self._metrics_schema_version = 1
        self._metrics_interval_seconds = 300
        self._metrics_host: dict[str, Any] = {}
        self._metrics_filesystems: list[dict[str, Any]] = []
        self._metrics_network_interfaces: list[dict[str, Any]] = []

    async def start(self) -> None:
        """Start MQTT supervision without blocking FastAPI startup on the network."""
        if not self.settings.aws_iot_enabled:
            self._set_mqtt_connection("not_configured")
            return
        if self._supervisor_task and not self._supervisor_task.done():
            return
        logger.info(
            "Starting AWS IoT MQTT subscription using %s authentication",
            self.settings.aws_iot_mqtt_auth,
        )
        self._stop_event = asyncio.Event()
        self._supervisor_task = asyncio.create_task(
            self._connection_supervisor(), name="aws-iot-mqtt-supervisor"
        )

    async def stop(self) -> None:
        if self._stop_event:
            self._stop_event.set()
        await self._disconnect_mqtt()
        if self._supervisor_task:
            try:
                await asyncio.wait_for(self._supervisor_task, timeout=2.0)
            except asyncio.TimeoutError:
                self._supervisor_task.cancel()
            except asyncio.CancelledError:
                pass
        self._supervisor_task = None
        self._set_mqtt_connection("stopped")

    def get_status(self) -> dict[str, Any]:
        with self._state_lock:
            return dict(self._latest_status)

    def get_metrics(self) -> dict[str, Any]:
        with self._state_lock:
            history = [dict(sample) for sample in self._metrics_history]
            return {
                "source_id": self._metrics_source_id,
                "schema_version": self._metrics_schema_version,
                "interval_seconds": self._metrics_interval_seconds,
                "host": dict(self._metrics_host),
                "filesystems": [dict(item) for item in self._metrics_filesystems],
                "network_interfaces": [
                    dict(item) for item in self._metrics_network_interfaces
                ],
                "latest": dict(history[-1]) if history else None,
                "history": history,
            }

    async def publish_activity(self, *, activity: str, area: str) -> dict[str, Any]:
        """Publish a validated activity decision for the monitoring firmware."""
        normalized_activity = str(activity).strip().upper()
        normalized_area = str(area).strip()

        if normalized_activity not in ACTIVITY_STATES:
            raise ValueError("Activity must be NORMAL or ABNORMAL")
        if not normalized_area or len(normalized_area) > MAX_AREA_LENGTH:
            raise ValueError(f"Area must contain 1 to {MAX_AREA_LENGTH} characters")
        if any(ord(character) < 32 for character in normalized_area):
            raise ValueError("Area contains unsupported control characters")

        async with self._publish_lock:
            status = self.get_status()
            if status["mqtt_connection"] != "connected":
                if not self.settings.aws_iot_mqtt_configured:
                    raise AwsIotNotConfiguredError(
                        "AWS IoT status subscription is not configured"
                    )
                raise AwsIotRealtimeUnavailableError(
                    "The backend is not connected to the AWS IoT status topic"
                )
            if status["connection"] != "online":
                raise AwsIotDeviceOfflineError("The ESP8266 is not reporting as online")

            now = time.monotonic()
            elapsed = now - self._last_publish_at
            minimum_interval = self.settings.aws_iot_command_min_interval
            if self._last_publish_at and elapsed < minimum_interval:
                raise AwsIotRateLimitError(minimum_interval - elapsed)

            command = {
                "activity": normalized_activity,
                "area": normalized_area,
            }
            command_id = str(uuid4())
            baseline_version = int(status["version"])
            published_at = datetime.now(timezone.utc).isoformat()
            self._last_publish_at = now
            try:
                await asyncio.to_thread(self._publish_sync, command)
            except Exception as exc:
                logger.warning("AWS IoT activity publish failed: %s", type(exc).__name__)
                raise AwsIotPublishError("AWS IoT rejected or could not publish the activity") from exc

        logger.info("Published AWS IoT activity command %s", command_id)
        return {
            "command_id": command_id,
            "publication_status": "published",
            "device_receipt": "unconfirmed",
            "requested": command,
            "baseline_version": baseline_version,
            "published_at": published_at,
            "message": (
                "Activity published to AWS IoT. Device execution remains unconfirmed until "
                "a newer status message is received."
            ),
        }

    async def publish_demo_reset(self) -> dict[str, Any]:
        """Publish an authenticated, retained reset request for the VPS monitor."""
        if not self.settings.aws_iot_enabled:
            raise AwsIotNotConfiguredError("AWS IoT is not enabled")

        async with self._publish_lock:
            now = time.monotonic()
            elapsed = now - self._last_publish_at
            minimum_interval = self.settings.aws_iot_command_min_interval
            if self._last_publish_at and elapsed < minimum_interval:
                raise AwsIotRateLimitError(minimum_interval - elapsed)

            request_id = str(uuid4())
            published_at = datetime.now(timezone.utc).isoformat()
            request = {
                "action": "RESET_DEMO",
                "request_id": request_id,
                "requested_at": published_at,
            }
            self._last_publish_at = now
            try:
                await asyncio.to_thread(
                    self._publish_payload_sync,
                    self.settings.aws_iot_control_topic,
                    request,
                    True,
                )
            except Exception as exc:
                logger.warning("AWS IoT demo reset publish failed: %s", type(exc).__name__)
                raise AwsIotPublishError("AWS IoT rejected the demo reset request") from exc

        return {
            "request_id": request_id,
            "publication_status": "published",
            "published_at": published_at,
            "message": "Demo reset published; waiting for the VPS monitor to confirm NORMAL.",
        }

    async def publish_security_rules(self, payload: dict[str, Any]) -> None:
        """Publish one fixed-schema, retained rule snapshot for the collector."""
        if not self.settings.aws_iot_enabled:
            raise AwsIotNotConfiguredError("AWS IoT is not enabled")
        if payload.get("schema_version") != 2 or payload.get("action") != "SYNC_RULES":
            raise ValueError("Invalid security rule synchronization payload")
        rules = payload.get("rules")
        if not isinstance(rules, list) or not rules or len(rules) > 100:
            raise ValueError("Security rule synchronization payload is not bounded")
        try:
            await asyncio.to_thread(
                self._publish_payload_sync,
                self.settings.aws_iot_control_topic,
                payload,
                True,
            )
        except Exception as exc:
            logger.warning("AWS IoT security rule publish failed: %s", type(exc).__name__)
            raise AwsIotPublishError("AWS IoT rejected the security rule update") from exc

    def ingest_status_payload(self, payload: bytes | str) -> bool:
        """Validate and store one firmware status payload. Returns False when ignored."""
        try:
            raw = payload.decode("utf-8") if isinstance(payload, bytes) else payload
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("status payload must be an object")
            connection = str(data.get("status", "")).strip().lower()
            led = str(data.get("led", "")).strip().upper()
            buzzer = str(data.get("buzzer", "")).strip().upper()
            if connection not in DEVICE_CONNECTIONS:
                raise ValueError("status must be online or offline")
            if led not in DEVICE_STATES or buzzer not in DEVICE_STATES:
                raise ValueError("LED and buzzer states must be ON or OFF")

            raw_activity = data.get("activity")
            if raw_activity is None:
                # Keep accepting the previous firmware shape during migration.
                activity = "UNKNOWN"
                area = None
                alert = False
                red_led = "UNKNOWN"
                green_led = led
            else:
                activity = str(raw_activity).strip().upper()
                if activity not in ACTIVITY_STATES:
                    raise ValueError("activity must be NORMAL or ABNORMAL")

                raw_area = data.get("area")
                if not isinstance(raw_area, str):
                    raise ValueError("area must be a string")
                area = raw_area.strip()
                if not area or len(area) > MAX_AREA_LENGTH:
                    raise ValueError(
                        f"area must contain 1 to {MAX_AREA_LENGTH} characters"
                    )
                if any(ord(character) < 32 for character in area):
                    raise ValueError("area contains unsupported control characters")

                alert = activity == "ABNORMAL"
                if "alert" in data and (
                    not isinstance(data["alert"], bool) or data["alert"] != alert
                ):
                    raise ValueError("alert must match the activity state")

                red_led = str(data.get("red_led", "")).strip().upper()
                green_led = str(data.get("green_led", "")).strip().upper()
                if red_led not in DEVICE_STATES or green_led not in DEVICE_STATES:
                    raise ValueError("red_led and green_led states must be ON or OFF")
                if green_led != led:
                    raise ValueError("led must match green_led")

                expected_outputs = (
                    ("ON", "OFF", "ON")
                    if activity == "ABNORMAL"
                    else ("OFF", "ON", "OFF")
                )
                if (red_led, green_led, buzzer) != expected_outputs:
                    raise ValueError("output states do not match the activity state")
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
            logger.warning("Ignored invalid AWS IoT status payload: %s", exc)
            return False

        with self._state_lock:
            self._latest_status.update(
                {
                    "connection": connection,
                    "led": led,
                    "buzzer": buzzer,
                    "red_led": red_led,
                    "green_led": green_led,
                    "activity": activity,
                    "area": area,
                    "alert": alert,
                    "last_updated": datetime.now(timezone.utc).isoformat(),
                    "version": int(self._latest_status["version"]) + 1,
                }
            )
            snapshot = dict(self._latest_status)
        self._emit_status(snapshot)
        return True

    def ingest_security_event_payload(self, payload: bytes | str) -> bool:
        """Validate and broadcast one normalized VPS security event."""

        try:
            initial_raw = payload.decode("utf-8") if isinstance(payload, bytes) else payload
            initial_data = json.loads(initial_raw)
            if not isinstance(initial_data, dict):
                raise ValueError("security event payload must be an object")
        except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
            logger.warning("Ignored invalid AWS IoT security event: %s", exc)
            return False

        if initial_data.get("schema_version") == 2:
            return self._ingest_security_v2(initial_data, initial_raw)

        def text_field(
            data: dict[str, Any],
            name: str,
            *,
            maximum: int,
            pattern: str | None = None,
        ) -> str:
            value = data.get(name)
            if not isinstance(value, str):
                raise ValueError(f"{name} must be a string")
            value = value.strip()
            if not value or len(value) > maximum:
                raise ValueError(f"{name} must contain 1 to {maximum} characters")
            if any(ord(character) < 32 for character in value):
                raise ValueError(f"{name} contains unsupported control characters")
            if pattern and not re.fullmatch(pattern, value):
                raise ValueError(f"{name} contains unsupported characters")
            return value

        def optional_identifier(data: dict[str, Any], name: str) -> str | None:
            if data.get(name) is None:
                return None
            return text_field(
                data,
                name,
                maximum=128,
                pattern=r"[A-Za-z0-9._:-]+",
            )

        try:
            raw = payload.decode("utf-8") if isinstance(payload, bytes) else payload
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("security event payload must be an object")

            activity = text_field(data, "activity", maximum=8).upper()
            if activity not in ACTIVITY_STATES:
                raise ValueError("activity must be NORMAL or ABNORMAL")

            area = text_field(data, "area", maximum=MAX_AREA_LENGTH)
            event_id = text_field(
                data,
                "event_id",
                maximum=128,
                pattern=r"[A-Za-z0-9._:-]+",
            )
            incident_id = optional_identifier(data, "incident_id")
            source = text_field(
                data,
                "source",
                maximum=64,
                pattern=r"[A-Za-z0-9._:-]+",
            )
            event_type = text_field(
                data,
                "event_type",
                maximum=64,
                pattern=r"[A-Za-z0-9._:-]+",
            )
            severity = text_field(data, "severity", maximum=8).lower()
            if severity not in SECURITY_SEVERITIES:
                raise ValueError("severity is invalid")
            message = text_field(data, "message", maximum=300)

            source_ip = data.get("source_ip")
            if source_ip is not None:
                if not isinstance(source_ip, str):
                    raise ValueError("source_ip must be a string or null")
                source_ip = str(ipaddress.ip_address(source_ip.strip()))

            raw_timestamp = text_field(data, "timestamp", maximum=40)
            timestamp = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                raise ValueError("timestamp must include a timezone")

            action = text_field(data, "action", maximum=8).upper()
            if action not in SECURITY_ACTIONS:
                raise ValueError("action is invalid")
            rule_id = optional_identifier(data, "rule_id")

            observed_count = data.get("observed_count")
            active_incidents = data.get("active_incidents")
            if (
                isinstance(observed_count, bool)
                or not isinstance(observed_count, int)
                or not 0 <= observed_count <= 1_000_000
            ):
                raise ValueError("observed_count must be a non-negative integer")
            if (
                isinstance(active_incidents, bool)
                or not isinstance(active_incidents, int)
                or not 0 <= active_incidents <= 10_000
            ):
                raise ValueError("active_incidents must be a non-negative integer")
            if activity == "NORMAL" and active_incidents != 0:
                raise ValueError("NORMAL events cannot have active incidents")
            if activity == "ABNORMAL" and active_incidents < 1:
                raise ValueError("ABNORMAL events require an active incident")

            event = {
                "event_id": event_id,
                "incident_id": incident_id,
                "activity": activity,
                "area": area,
                "source": source,
                "event_type": event_type,
                "severity": severity,
                "message": message,
                "source_ip": source_ip,
                "timestamp": timestamp.astimezone(timezone.utc).isoformat(),
                "action": action,
                "rule_id": rule_id,
                "observed_count": observed_count,
                "active_incidents": active_incidents,
            }
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
        ) as exc:
            logger.warning("Ignored invalid AWS IoT security event: %s", exc)
            return False

        if self._on_security:
            try:
                if self._on_security(data) is False:
                    return False
            except Exception as exc:
                logger.warning("Could not enqueue legacy security event: %s", type(exc).__name__)
                return False

        with self._state_lock:
            self._latest_status.update(
                {
                    "security_event": event,
                    "version": int(self._latest_status["version"]) + 1,
                }
            )
            snapshot = dict(self._latest_status)
        self._emit_status(snapshot)
        return True

    def _ingest_security_v2(self, data: dict[str, Any], raw: str) -> bool:
        try:
            if len(raw.encode("utf-8")) > 128_000:
                raise ValueError("security telemetry exceeds the size limit")
            kind = data.get("kind")
            if kind not in {"event", "incident", "health", "rule_ack"}:
                raise ValueError("security telemetry kind is invalid")
            collector_id = data.get("collector_id")
            if (
                not isinstance(collector_id, str)
                or not 1 <= len(collector_id) <= 64
                or not re.fullmatch(r"[A-Za-z0-9._:-]+", collector_id)
            ):
                raise ValueError("collector_id is invalid")
            required = {
                "event": ("event_uid", "event_type", "source", "observed_at"),
                "incident": (
                    "incident_uid",
                    "rule_id",
                    "incident_type",
                    "title",
                    "observed_at",
                ),
                "health": ("status", "observed_at"),
                "rule_ack": ("request_id", "observed_at", "rules"),
            }[kind]
            if any(data.get(name) is None for name in required):
                raise ValueError("security telemetry is missing a required field")
        except (TypeError, ValueError) as exc:
            logger.warning("Ignored invalid AWS IoT security telemetry: %s", exc)
            return False

        if self._on_security:
            try:
                if self._on_security(data) is False:
                    return False
            except Exception as exc:
                logger.warning("Could not enqueue security telemetry: %s", type(exc).__name__)
                return False

        if kind == "incident" and str(data.get("action", "")).lower() in {
            "opened",
            "updated",
            "state",
        }:
            severity = str(data.get("severity", "medium")).lower()
            if severity in SECURITY_SEVERITIES:
                event = {
                    "event_id": str(data.get("event_uid") or data.get("incident_uid")),
                    "incident_id": str(data.get("incident_uid")),
                    "activity": "ABNORMAL",
                    "area": str(data.get("area") or "VPS-SECURITY")[:MAX_AREA_LENGTH],
                    "source": str(data.get("source") or "security-monitor")[:64],
                    "event_type": str(data.get("incident_type"))[:64],
                    "severity": severity,
                    "message": str(data.get("title"))[:300],
                    "source_ip": data.get("source_ip"),
                    "timestamp": str(data.get("observed_at")),
                    "action": "OPENED" if str(data.get("action")).lower() == "opened" else "STATE",
                    "rule_id": data.get("rule_id"),
                    "observed_count": int(data.get("occurrences") or 1),
                    "active_incidents": max(1, int(data.get("active_incidents") or 1)),
                }
                with self._state_lock:
                    self._latest_status.update(
                        {
                            "security_event": event,
                            "version": int(self._latest_status["version"]) + 1,
                        }
                    )
                    snapshot = dict(self._latest_status)
                self._emit_status(snapshot)
        return True

    def ingest_metrics_payload(self, payload: bytes | str) -> bool:
        """Validate and replace the retained VPS metric history snapshot."""

        def number_field(
            data: dict[str, Any],
            name: str,
            *,
            minimum: float = 0,
            maximum: float | None = None,
        ) -> float:
            value = data.get(name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{name} must be a number")
            result = float(value)
            if not math.isfinite(result) or result < minimum:
                raise ValueError(f"{name} is outside the supported range")
            if maximum is not None and result > maximum:
                raise ValueError(f"{name} is outside the supported range")
            return round(result, 3)

        def integer_field(
            data: dict[str, Any],
            name: str,
            *,
            minimum: int = 0,
            maximum: int = 2**63 - 1,
        ) -> int:
            value = data.get(name)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < minimum
                or value > maximum
            ):
                raise ValueError(f"{name} is outside the supported range")
            return value

        def optional_number_field(
            data: dict[str, Any],
            name: str,
            *,
            minimum: float = 0,
            maximum: float | None = None,
        ) -> float | None:
            if data.get(name) is None:
                return None
            return number_field(data, name, minimum=minimum, maximum=maximum)

        def optional_integer_field(
            data: dict[str, Any],
            name: str,
            *,
            minimum: int = 0,
            maximum: int = 2**63 - 1,
        ) -> int | None:
            if data.get(name) is None:
                return None
            return integer_field(data, name, minimum=minimum, maximum=maximum)

        def optional_text(
            data: dict[str, Any],
            name: str,
            *,
            maximum: int,
        ) -> str | None:
            value = data.get(name)
            if value is None:
                return None
            if not isinstance(value, str):
                raise ValueError(f"{name} must be a string or null")
            value = value.strip()
            if not value:
                return None
            if len(value) > maximum or any(ord(character) < 32 for character in value):
                raise ValueError(f"{name} contains unsupported characters")
            return value

        try:
            raw = payload.decode("utf-8") if isinstance(payload, bytes) else payload
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("metrics payload must be an object")
            schema_version = data.get("schema_version")
            if isinstance(schema_version, bool) or schema_version not in {1, 2}:
                raise ValueError("metrics schema_version is unsupported")

            interval_seconds = integer_field(
                data,
                "interval_seconds",
                minimum=60,
                maximum=3600,
            )
            source_id = data.get("source_id") or "vps"
            if (
                not isinstance(source_id, str)
                or not 1 <= len(source_id) <= 64
                or not re.fullmatch(r"[A-Za-z0-9._:-]+", source_id)
            ):
                raise ValueError("metrics source_id is invalid")

            raw_host = data.get("host", {})
            if not isinstance(raw_host, dict):
                raise ValueError("metrics host must be an object")
            host = {
                "hostname": optional_text(raw_host, "hostname", maximum=253),
                "ip_address": optional_text(raw_host, "ip_address", maximum=45),
                "os_name": optional_text(raw_host, "os_name", maximum=128),
                "os_version": optional_text(raw_host, "os_version", maximum=128),
                "kernel_version": optional_text(
                    raw_host, "kernel_version", maximum=128
                ),
                "architecture": optional_text(raw_host, "architecture", maximum=32),
            }
            if host["ip_address"] is not None:
                host["ip_address"] = str(ipaddress.ip_address(host["ip_address"]))

            raw_filesystems = data.get("filesystems", [])
            if not isinstance(raw_filesystems, list) or len(raw_filesystems) > 64:
                raise ValueError("metrics filesystems must be a bounded array")
            filesystems: list[dict[str, Any]] = []
            for item in raw_filesystems:
                if not isinstance(item, dict):
                    raise ValueError("each filesystem must be an object")
                mountpoint = optional_text(item, "mountpoint", maximum=256)
                filesystem_type = optional_text(
                    item, "filesystem_type", maximum=32
                )
                if not mountpoint or not mountpoint.startswith("/") or not filesystem_type:
                    raise ValueError("filesystem identity is invalid")
                total_bytes = integer_field(item, "total_bytes", minimum=1)
                used_bytes = integer_field(item, "used_bytes")
                available_bytes = integer_field(item, "available_bytes")
                if used_bytes > total_bytes or available_bytes > total_bytes:
                    raise ValueError("filesystem usage exceeds its capacity")
                read_only = item.get("read_only")
                if not isinstance(read_only, bool):
                    raise ValueError("filesystem read_only must be boolean")
                filesystems.append(
                    {
                        "mountpoint": mountpoint,
                        "filesystem_type": filesystem_type,
                        "total_bytes": total_bytes,
                        "used_bytes": used_bytes,
                        "available_bytes": available_bytes,
                        "percent": number_field(item, "percent", maximum=100),
                        "read_only": read_only,
                    }
                )

            raw_interfaces = data.get("network_interfaces", [])
            if not isinstance(raw_interfaces, list) or len(raw_interfaces) > 64:
                raise ValueError("network_interfaces must be a bounded array")
            network_interfaces: list[dict[str, Any]] = []
            for item in raw_interfaces:
                if not isinstance(item, dict):
                    raise ValueError("each network interface must be an object")
                name = optional_text(item, "name", maximum=64)
                status = optional_text(item, "status", maximum=16)
                if not name or not re.fullmatch(r"[A-Za-z0-9_.:@-]+", name):
                    raise ValueError("network interface name is invalid")
                if status not in {
                    "up",
                    "down",
                    "unknown",
                    "dormant",
                    "lowerlayerdown",
                    "notpresent",
                    "testing",
                }:
                    raise ValueError("network interface status is invalid")
                network_interfaces.append(
                    {
                        "name": name,
                        "status": status,
                        "mac_address": optional_text(
                            item, "mac_address", maximum=32
                        ),
                        "mtu": optional_integer_field(
                            item, "mtu", minimum=68, maximum=1_000_000
                        ),
                        "rx_bytes": integer_field(item, "rx_bytes"),
                        "tx_bytes": integer_field(item, "tx_bytes"),
                    }
                )
            records = data.get("samples")
            if (
                not isinstance(records, list)
                or not records
                or len(records) > self.settings.aws_iot_metrics_history_limit
            ):
                raise ValueError("metrics samples must be a non-empty bounded array")

            history: list[dict[str, Any]] = []
            timestamps: list[datetime] = []
            previous: dict[str, Any] | None = None
            for record in records:
                if not isinstance(record, dict):
                    raise ValueError("each metrics sample must be an object")
                raw_timestamp = record.get("timestamp")
                if not isinstance(raw_timestamp, str) or len(raw_timestamp) > 40:
                    raise ValueError("metrics timestamp must be an ISO timestamp")
                timestamp = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
                if timestamp.tzinfo is None:
                    raise ValueError("metrics timestamp must include a timezone")
                timestamp = timestamp.astimezone(timezone.utc)
                if timestamps and timestamp <= timestamps[-1]:
                    raise ValueError("metrics timestamps must be strictly increasing")

                cpu_count = integer_field(
                    record, "cpu_count", minimum=1, maximum=1024
                )
                raw_per_core = record.get("cpu_per_core_percent", [])
                if not isinstance(raw_per_core, list) or len(raw_per_core) > cpu_count:
                    raise ValueError("cpu_per_core_percent is invalid")
                per_core: list[float] = []
                for value in raw_per_core:
                    if isinstance(value, bool) or not isinstance(value, (int, float)):
                        raise ValueError("per-core CPU utilization must be numeric")
                    numeric = float(value)
                    if not math.isfinite(numeric) or not 0 <= numeric <= 100:
                        raise ValueError("per-core CPU utilization is invalid")
                    per_core.append(round(numeric, 3))

                sample: dict[str, Any] = {
                    "timestamp": timestamp.isoformat(),
                    "cpu_percent": number_field(
                        record, "cpu_percent", maximum=100
                    ),
                    "cpu_count": cpu_count,
                    "cpu_per_core_percent": per_core,
                    "memory_percent": number_field(
                        record, "memory_percent", maximum=100
                    ),
                    "memory_used_bytes": integer_field(record, "memory_used_bytes"),
                    "memory_total_bytes": integer_field(
                        record, "memory_total_bytes", minimum=1
                    ),
                    "memory_available_bytes": optional_integer_field(
                        record, "memory_available_bytes"
                    ),
                    "memory_cached_bytes": integer_field(
                        record, "memory_cached_bytes"
                    ),
                    "memory_buffers_bytes": optional_integer_field(
                        record, "memory_buffers_bytes"
                    ),
                    "swap_percent": optional_number_field(
                        record, "swap_percent", maximum=100
                    ),
                    "swap_used_bytes": optional_integer_field(
                        record, "swap_used_bytes"
                    ),
                    "swap_total_bytes": optional_integer_field(
                        record, "swap_total_bytes"
                    ),
                    "disk_percent": number_field(
                        record, "disk_percent", maximum=100
                    ),
                    "disk_used_bytes": integer_field(record, "disk_used_bytes"),
                    "disk_total_bytes": integer_field(
                        record, "disk_total_bytes", minimum=1
                    ),
                    "disk_available_bytes": optional_integer_field(
                        record, "disk_available_bytes"
                    ),
                    "disk_read_bytes": optional_integer_field(
                        record, "disk_read_bytes"
                    ),
                    "disk_write_bytes": optional_integer_field(
                        record, "disk_write_bytes"
                    ),
                    "disk_read_bytes_per_second": None,
                    "disk_write_bytes_per_second": None,
                    "disk_read_operations": optional_integer_field(
                        record, "disk_read_operations"
                    ),
                    "disk_write_operations": optional_integer_field(
                        record, "disk_write_operations"
                    ),
                    "load_1": number_field(record, "load_1", maximum=1_000_000),
                    "load_5": number_field(record, "load_5", maximum=1_000_000),
                    "load_15": number_field(record, "load_15", maximum=1_000_000),
                    "network_rx_bytes": integer_field(record, "network_rx_bytes"),
                    "network_tx_bytes": integer_field(record, "network_tx_bytes"),
                    "network_rx_bytes_per_second": None,
                    "network_tx_bytes_per_second": None,
                    "uptime_seconds": integer_field(record, "uptime_seconds"),
                    "process_count": integer_field(
                        record, "process_count", maximum=10_000_000
                    ),
                }
                if sample["memory_used_bytes"] > sample["memory_total_bytes"]:
                    raise ValueError("memory used cannot exceed memory total")
                if sample["memory_cached_bytes"] > sample["memory_total_bytes"]:
                    raise ValueError("memory cache cannot exceed memory total")
                if (
                    sample["memory_available_bytes"] is not None
                    and sample["memory_available_bytes"] > sample["memory_total_bytes"]
                ):
                    raise ValueError("memory available cannot exceed memory total")
                if (
                    sample["memory_buffers_bytes"] is not None
                    and sample["memory_buffers_bytes"] > sample["memory_total_bytes"]
                ):
                    raise ValueError("memory buffers cannot exceed memory total")
                if (
                    sample["swap_total_bytes"] is not None
                    and sample["swap_used_bytes"] is not None
                    and sample["swap_used_bytes"] > sample["swap_total_bytes"]
                ):
                    raise ValueError("swap used cannot exceed swap total")
                if sample["disk_used_bytes"] > sample["disk_total_bytes"]:
                    raise ValueError("disk used cannot exceed disk total")
                if (
                    sample["disk_available_bytes"] is not None
                    and sample["disk_available_bytes"] > sample["disk_total_bytes"]
                ):
                    raise ValueError("disk available cannot exceed disk total")

                if previous is not None:
                    elapsed = (timestamp - timestamps[-1]).total_seconds()
                    if (
                        elapsed > 0
                        and sample["network_rx_bytes"] >= previous["network_rx_bytes"]
                    ):
                        sample["network_rx_bytes_per_second"] = round(
                            (sample["network_rx_bytes"] - previous["network_rx_bytes"])
                            / elapsed,
                            2,
                        )
                    if (
                        elapsed > 0
                        and sample["network_tx_bytes"] >= previous["network_tx_bytes"]
                    ):
                        sample["network_tx_bytes_per_second"] = round(
                            (sample["network_tx_bytes"] - previous["network_tx_bytes"])
                            / elapsed,
                            2,
                        )
                    if (
                        elapsed > 0
                        and sample["disk_read_bytes"] is not None
                        and previous["disk_read_bytes"] is not None
                        and sample["disk_read_bytes"] >= previous["disk_read_bytes"]
                    ):
                        sample["disk_read_bytes_per_second"] = round(
                            (sample["disk_read_bytes"] - previous["disk_read_bytes"])
                            / elapsed,
                            2,
                        )
                    if (
                        elapsed > 0
                        and sample["disk_write_bytes"] is not None
                        and previous["disk_write_bytes"] is not None
                        and sample["disk_write_bytes"] >= previous["disk_write_bytes"]
                    ):
                        sample["disk_write_bytes_per_second"] = round(
                            (sample["disk_write_bytes"] - previous["disk_write_bytes"])
                            / elapsed,
                            2,
                        )

                timestamps.append(timestamp)
                history.append(sample)
                previous = sample

            raw_generated_at = data.get("generated_at")
            if not isinstance(raw_generated_at, str) or len(raw_generated_at) > 40:
                raise ValueError("generated_at must be an ISO timestamp")
            generated_at = datetime.fromisoformat(
                raw_generated_at.replace("Z", "+00:00")
            )
            if generated_at.tzinfo is None:
                raise ValueError("generated_at must include a timezone")
            if generated_at.astimezone(timezone.utc) != timestamps[-1]:
                raise ValueError("generated_at must match the latest sample")

        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
            OverflowError,
        ) as exc:
            logger.warning("Ignored invalid AWS IoT metrics payload: %s", exc)
            return False

        with self._state_lock:
            self._metrics_history.clear()
            self._metrics_history.extend(history)
            self._metrics_source_id = source_id
            self._metrics_schema_version = schema_version
            self._metrics_interval_seconds = interval_seconds
            self._metrics_host = host
            self._metrics_filesystems = filesystems
            self._metrics_network_interfaces = network_interfaces
            latest = dict(history[-1])
            snapshot = self.get_metrics()
        self._emit_metrics_snapshot(snapshot)
        self._emit_metrics(latest)
        return True

    async def _connection_supervisor(self) -> None:
        assert self._stop_event is not None
        retry_delay = 1.0
        while not self._stop_event.is_set():
            self._set_mqtt_connection("connecting")
            try:
                await asyncio.to_thread(self._connect_and_subscribe_sync)
                retry_delay = 1.0
                await self._stop_event.wait()
                break
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("AWS IoT MQTT connection failed: %s", type(exc).__name__)
                self._set_mqtt_connection("error")
                await self._disconnect_mqtt()
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=retry_delay)
                except asyncio.TimeoutError:
                    retry_delay = min(retry_delay * 2, 30.0)

    def _connect_and_subscribe_sync(self) -> None:
        from awscrt import mqtt
        from awsiot import mqtt_connection_builder

        connection_options = {
            "endpoint": self.settings.aws_iot_endpoint,
            "client_id": self.settings.aws_iot_client_id,
            "clean_session": False,
            "keep_alive_secs": 30,
            "on_connection_interrupted": self._on_connection_interrupted,
            "on_connection_resumed": self._on_connection_resumed,
        }
        if self.settings.aws_iot_mqtt_auth == "mtls":
            connection = mqtt_connection_builder.mtls_from_path(
                cert_filepath=str(self.settings.aws_iot_cert_path),
                pri_key_filepath=str(self.settings.aws_iot_private_key_path),
                ca_filepath=str(self.settings.aws_iot_root_ca_path),
                **connection_options,
            )
        else:
            from awscrt.auth import AwsCredentialsProvider

            credentials_provider = AwsCredentialsProvider.new_default_chain()
            self._mqtt_credentials_provider = credentials_provider
            connection = mqtt_connection_builder.websockets_with_default_aws_signing(
                region=self.settings.aws_region,
                credentials_provider=credentials_provider,
                **connection_options,
            )
        with self._state_lock:
            self._mqtt_connection = connection

        connection.connect().result(timeout=self.settings.aws_iot_connect_timeout)
        for topic in (
            self.settings.aws_iot_status_topic,
            self.settings.aws_iot_alert_topic,
            self.settings.aws_iot_metrics_topic,
            self.settings.aws_iot_mikrotik_metrics_topic,
        ):
            subscribe_future, _ = connection.subscribe(
                topic=topic,
                qos=mqtt.QoS.AT_LEAST_ONCE,
                callback=self._on_mqtt_message,
            )
            subscribe_future.result(timeout=self.settings.aws_iot_connect_timeout)
        self._set_mqtt_connection("connected")
        logger.info(
            "Subscribed to the configured AWS IoT status, alert, VPS, and MikroTik topics"
        )

    async def _disconnect_mqtt(self) -> None:
        with self._state_lock:
            connection = self._mqtt_connection
            self._mqtt_connection = None
        if connection is None:
            return

        def disconnect() -> None:
            try:
                connection.disconnect().result(timeout=2.0)
            except Exception:
                pass

        await asyncio.to_thread(disconnect)

    def _on_mqtt_message(
        self,
        topic: str,
        payload: bytes,
        dup: bool | None = None,
        qos: Any = None,
        retain: bool | None = None,
        **_: Any,
    ) -> None:
        if topic == self.settings.aws_iot_status_topic:
            self.ingest_status_payload(payload)
        elif topic == self.settings.aws_iot_alert_topic:
            self.ingest_security_event_payload(payload)
        elif topic == self.settings.aws_iot_metrics_topic:
            self.ingest_metrics_payload(payload)
        elif topic == self.settings.aws_iot_mikrotik_metrics_topic:
            if self._on_mikrotik_metrics:
                try:
                    self._on_mikrotik_metrics(payload)
                except Exception as exc:
                    logger.warning(
                        "Could not ingest MikroTik telemetry: %s", type(exc).__name__
                    )

    def _on_connection_interrupted(self, connection: Any, error: Exception, **_: Any) -> None:
        logger.warning("AWS IoT MQTT connection interrupted: %s", type(error).__name__)
        self._set_mqtt_connection("disconnected")

    def _on_connection_resumed(
        self,
        connection: Any,
        return_code: Any,
        session_present: bool,
        **_: Any,
    ) -> None:
        from awscrt import mqtt

        if return_code != mqtt.ConnectReturnCode.ACCEPTED:
            self._set_mqtt_connection("error")
            return
        self._set_mqtt_connection("connected")
        logger.info("AWS IoT MQTT connection resumed")
        if not session_present:
            try:
                resubscribe_future, _ = connection.resubscribe_existing_topics()
                resubscribe_future.add_done_callback(self._on_resubscribe_complete)
            except Exception as exc:
                logger.warning("AWS IoT resubscribe failed: %s", type(exc).__name__)
                self._set_mqtt_connection("error")

    def _on_resubscribe_complete(self, future: Any) -> None:
        try:
            result = future.result()
            topics = result.get("topics", []) if isinstance(result, dict) else []
            if any(qos is None for _, qos in topics):
                raise RuntimeError("AWS IoT rejected a status-topic resubscription")
            logger.info("AWS IoT subscriptions restored")
        except Exception as exc:
            logger.warning("AWS IoT resubscribe failed: %s", type(exc).__name__)
            self._set_mqtt_connection("error")

    def _publish_sync(self, command: dict[str, str]) -> None:
        self._publish_payload_sync(
            self.settings.aws_iot_command_topic,
            command,
            False,
        )

    def _publish_payload_sync(
        self,
        topic: str,
        payload: dict[str, Any],
        retain: bool,
    ) -> None:
        client = self._get_publish_client()
        client.publish(
            topic=topic,
            qos=1,
            retain=retain,
            payload=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
        )

    def _get_publish_client(self) -> Any:
        if self._publish_client is None:
            import boto3
            from botocore.config import Config

            timeout = self.settings.aws_iot_publish_timeout
            self._publish_client = boto3.client(
                "iot-data",
                region_name=self.settings.aws_region,
                endpoint_url=f"https://{self.settings.aws_iot_endpoint}",
                config=Config(
                    connect_timeout=timeout,
                    read_timeout=timeout,
                    retries={"max_attempts": 3, "mode": "standard"},
                ),
            )
        return self._publish_client

    def _set_mqtt_connection(self, connection: str) -> None:
        with self._state_lock:
            if self._latest_status["mqtt_connection"] == connection:
                return
            self._latest_status["mqtt_connection"] = connection
            snapshot = dict(self._latest_status)
        self._emit_status(snapshot)

    def _emit_status(self, status: dict[str, Any]) -> None:
        if not self._on_status:
            return
        try:
            self._on_status(status)
        except Exception as exc:
            logger.warning("Could not enqueue IoT status broadcast: %s", type(exc).__name__)

    def _emit_metrics(self, metrics: dict[str, Any]) -> None:
        if not self._on_metrics:
            return
        try:
            self._on_metrics(metrics)
        except Exception as exc:
            logger.warning("Could not enqueue VPS metrics broadcast: %s", type(exc).__name__)

    def _emit_metrics_snapshot(self, snapshot: dict[str, Any]) -> None:
        if not self._on_metrics_snapshot:
            return
        try:
            self._on_metrics_snapshot(snapshot)
        except Exception as exc:
            logger.warning("Could not persist VPS metrics snapshot: %s", type(exc).__name__)
