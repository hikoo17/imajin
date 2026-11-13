from __future__ import annotations

import json
import os
import unittest
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path

import httpx

os.environ["AWS_IOT_ENABLED"] = "false"
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["INITIAL_ADMIN_USERNAME"] = "admin"
os.environ["INITIAL_ADMIN_PASSWORD"] = "admin-test-password"
os.environ["INITIAL_EMPLOYEE_USERNAME"] = "pegawai"
os.environ["INITIAL_EMPLOYEE_PASSWORD"] = "employee-test-password"

from config import get_settings
from main import app
from services.aws_iot import AwsIotDeviceOfflineError, AwsIotService


def metric_sample(timestamp: str, *, network_rx_bytes: int = 1_000) -> dict:
    return {
        "timestamp": timestamp,
        "cpu_percent": 25.0,
        "cpu_count": 2,
        "memory_percent": 50.0,
        "memory_used_bytes": 2_000,
        "memory_total_bytes": 4_000,
        "memory_cached_bytes": 500,
        "disk_percent": 40.0,
        "disk_used_bytes": 4_000,
        "disk_total_bytes": 10_000,
        "load_1": 0.5,
        "load_5": 0.4,
        "load_15": 0.3,
        "network_rx_bytes": network_rx_bytes,
        "network_tx_bytes": 2_000,
        "uptime_seconds": 3_600,
        "process_count": 100,
    }


class StubIotService:
    def __init__(self) -> None:
        self.published: dict[str, str] | None = None
        self.status = {
            "device": "esp8266",
            "connection": "online",
            "buzzer": "OFF",
            "led": "ON",
            "red_led": "OFF",
            "green_led": "ON",
            "activity": "NORMAL",
            "area": "Lobby",
            "alert": False,
            "security_event": None,
            "last_updated": "2026-11-08T12:00:00+00:00",
            "mqtt_connection": "connected",
            "version": 4,
        }
        self.metrics = {
            "latest": None,
            "history": [],
        }

    def get_status(self) -> dict:
        return dict(self.status)

    def get_metrics(self) -> dict:
        return {
            "latest": self.metrics["latest"],
            "history": list(self.metrics["history"]),
        }

    async def publish_activity(self, *, activity: str, area: str) -> dict:
        self.published = {"activity": activity, "area": area}
        if self.status["connection"] != "online":
            raise AwsIotDeviceOfflineError("The ESP8266 is not reporting as online")
        return {
            "command_id": "activity-1",
            "publication_status": "published",
            "device_receipt": "unconfirmed",
            "requested": {"activity": activity, "area": area},
            "baseline_version": self.status["version"],
            "published_at": "2026-11-08T12:00:01+00:00",
            "message": "Activity published; awaiting status.",
        }

    async def publish_demo_reset(self) -> dict:
        self.published = {"action": "RESET_DEMO"}
        return {
            "request_id": "00000000-0000-4000-8000-000000000001",
            "publication_status": "published",
            "published_at": "2026-11-08T12:00:01+00:00",
            "message": "Demo reset published.",
        }


@asynccontextmanager
async def api_client(service: StubIotService, *, role: str = "admin"):
    async with app.router.lifespan_context(app):
        original = app.state.iot
        app.state.iot = service
        transport = httpx.ASGITransport(app=app)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                credentials = {
                    "admin": ("admin", "admin-test-password"),
                    "pegawai": ("pegawai", "employee-test-password"),
                }[role]
                login = await client.post(
                    "/api/auth/login",
                    json={"username": credentials[0], "password": credentials[1]},
                )
                assert login.status_code == 200
                yield client
        finally:
            app.state.iot = original


class IotApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_status_returns_latest_confirmed_state(self) -> None:
        service = StubIotService()
        async with api_client(service) as client:
            response = await client.get("/api/iot/status")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["activity"], "NORMAL")
        self.assertEqual(response.json()["area"], "Lobby")
        self.assertEqual(response.json()["version"], 4)

    async def test_activity_endpoint_publishes_status_and_area(self) -> None:
        service = StubIotService()
        async with api_client(service) as client:
            response = await client.post(
                "/api/iot/activity",
                json={"activity": "ABNORMAL", "area": "Lobby Utama"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            service.published,
            {"activity": "ABNORMAL", "area": "Lobby Utama"},
        )
        self.assertEqual(response.json()["requested"]["area"], "Lobby Utama")

    async def test_metrics_endpoint_returns_history(self) -> None:
        service = StubIotService()
        sample = metric_sample("2026-11-08T12:00:00+00:00")
        service.metrics = {"latest": sample, "history": [sample]}
        async with api_client(service) as client:
            response = await client.get("/api/iot/metrics")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["history"]), 1)
        self.assertEqual(response.json()["latest"]["cpu_percent"], 25.0)

    async def test_offline_device_is_a_conflict(self) -> None:
        service = StubIotService()
        service.status["connection"] = "offline"
        async with api_client(service) as client:
            response = await client.post(
                "/api/iot/activity",
                json={"activity": "ABNORMAL", "area": "Lobby"},
            )

        self.assertEqual(response.status_code, 409)

    async def test_demo_reset_does_not_require_device_to_be_online(self) -> None:
        service = StubIotService()
        service.status["connection"] = "offline"
        async with api_client(service) as client:
            response = await client.post("/api/iot/reset-demo")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(service.published, {"action": "RESET_DEMO"})

    async def test_employee_can_read_dashboard_but_cannot_reset(self) -> None:
        service = StubIotService()
        async with api_client(service, role="pegawai") as client:
            status_response = await client.get("/api/iot/status")
            reset_response = await client.post("/api/iot/reset-demo")

        self.assertEqual(status_response.status_code, 200)
        self.assertEqual(reset_response.status_code, 403)


class AwsIotServiceTests(unittest.IsolatedAsyncioTestCase):
    def service(self) -> AwsIotService:
        placeholder = Path(__file__)
        settings = replace(
            get_settings(),
            aws_iot_cert_path=placeholder,
            aws_iot_private_key_path=placeholder,
            aws_iot_root_ca_path=placeholder,
        )
        return AwsIotService(settings)

    async def test_valid_status_payload_updates_actual_state_and_version(self) -> None:
        service = self.service()
        service._set_mqtt_connection("connected")

        accepted = service.ingest_status_payload(
            b'{"status":"online","buzzer":"ON","led":"OFF"}'
        )

        self.assertTrue(accepted)
        self.assertEqual(service.get_status()["buzzer"], "ON")
        self.assertEqual(service.get_status()["version"], 1)

    async def test_invalid_status_payload_is_ignored(self) -> None:
        service = self.service()

        accepted = service.ingest_status_payload(b'{"status":"online","led":"MAYBE"}')

        self.assertFalse(accepted)
        self.assertEqual(service.get_status()["version"], 0)

    async def test_activity_status_exposes_alert_and_area(self) -> None:
        service = self.service()
        service._set_mqtt_connection("connected")

        accepted = service.ingest_status_payload(
            b'{"status":"online","activity":"ABNORMAL","area":"Lobby Utama",'
            b'"alert":true,"red_led":"ON","green_led":"OFF",'
            b'"buzzer":"ON","led":"OFF"}'
        )

        status = service.get_status()
        self.assertTrue(accepted)
        self.assertEqual(status["activity"], "ABNORMAL")
        self.assertEqual(status["area"], "Lobby Utama")
        self.assertTrue(status["alert"])
        self.assertEqual(status["red_led"], "ON")

    async def test_inconsistent_activity_outputs_are_ignored(self) -> None:
        service = self.service()

        accepted = service.ingest_status_payload(
            b'{"status":"online","activity":"NORMAL","area":"Lobby",'
            b'"alert":false,"red_led":"ON","green_led":"OFF",'
            b'"buzzer":"ON","led":"OFF"}'
        )

        self.assertFalse(accepted)
        self.assertEqual(service.get_status()["version"], 0)

    async def test_security_event_is_validated_and_exposed(self) -> None:
        service = self.service()

        accepted = service.ingest_security_event_payload(
            b'{"event_id":"event-1","incident_id":"incident-1",'
            b'"activity":"ABNORMAL","area":"VPS-SSH","source":"journal",'
            b'"event_type":"ssh_bruteforce","severity":"high",'
            b'"message":"Repeated SSH authentication failures",'
            b'"source_ip":"203.0.113.10","timestamp":"2026-11-08T12:00:00Z",'
            b'"action":"OPENED","rule_id":"ssh-failed-login",'
            b'"observed_count":5,"active_incidents":1}'
        )

        event = service.get_status()["security_event"]
        self.assertTrue(accepted)
        self.assertEqual(event["event_type"], "ssh_bruteforce")
        self.assertEqual(event["source_ip"], "203.0.113.10")
        self.assertEqual(service.get_status()["version"], 1)

    async def test_invalid_security_event_is_ignored(self) -> None:
        service = self.service()

        accepted = service.ingest_security_event_payload(
            b'{"event_id":"event-1","activity":"ABNORMAL",'
            b'"area":"VPS-SSH","source":"journal","event_type":"ssh",'
            b'"severity":"high","message":"Failed login",'
            b'"source_ip":"not-an-ip","timestamp":"2026-11-08T12:00:00Z",'
            b'"action":"OPENED","observed_count":5,"active_incidents":1}'
        )

        self.assertFalse(accepted)
        self.assertIsNone(service.get_status()["security_event"])

    async def test_versioned_security_health_is_validated_and_forwarded(self) -> None:
        forwarded: list[dict] = []
        settings = replace(
            get_settings(),
            aws_iot_cert_path=Path(__file__),
            aws_iot_private_key_path=Path(__file__),
            aws_iot_root_ca_path=Path(__file__),
        )
        service = AwsIotService(settings, on_security=forwarded.append)

        accepted = service.ingest_security_event_payload(
            json.dumps(
                {
                    "schema_version": 2,
                    "kind": "health",
                    "collector_id": "vps-test",
                    "status": "running",
                    "version": "2.0.0",
                    "observed_at": "2026-11-11T12:00:00Z",
                    "sources": [],
                    "capabilities": {},
                    "snapshot": {},
                    "diagnostics": {},
                }
            )
        )

        self.assertTrue(accepted)
        self.assertEqual(forwarded[0]["kind"], "health")

    async def test_metrics_snapshot_is_validated_and_network_rate_is_derived(self) -> None:
        service = self.service()
        first = metric_sample("2026-11-08T12:00:00Z", network_rx_bytes=1_000)
        second = metric_sample("2026-11-08T12:05:00Z", network_rx_bytes=4_000)

        accepted = service.ingest_metrics_payload(
            json.dumps(
                {
                    "schema_version": 1,
                    "generated_at": second["timestamp"],
                    "interval_seconds": 300,
                    "samples": [first, second],
                }
            )
        )

        metrics = service.get_metrics()
        self.assertTrue(accepted)
        self.assertEqual(len(metrics["history"]), 2)
        self.assertEqual(metrics["latest"]["network_rx_bytes_per_second"], 10.0)

    async def test_invalid_metrics_snapshot_is_ignored(self) -> None:
        service = self.service()
        sample = metric_sample("2026-11-08T12:00:00Z")
        sample["memory_percent"] = 120

        accepted = service.ingest_metrics_payload(
            json.dumps(
                {
                    "schema_version": 1,
                    "generated_at": sample["timestamp"],
                    "interval_seconds": 300,
                    "samples": [sample],
                }
            )
        )

        self.assertFalse(accepted)
        self.assertEqual(service.get_metrics()["history"], [])

    async def test_version_two_metrics_include_inventory_and_disk_io_rates(self) -> None:
        forwarded: list[dict] = []
        settings = replace(
            get_settings(),
            aws_iot_cert_path=Path(__file__),
            aws_iot_private_key_path=Path(__file__),
            aws_iot_root_ca_path=Path(__file__),
        )
        service = AwsIotService(settings, on_metrics_snapshot=forwarded.append)
        first = {
            **metric_sample("2026-11-08T12:00:00Z"),
            "cpu_per_core_percent": [20.0, 30.0],
            "memory_available_bytes": 2_000,
            "memory_buffers_bytes": 100,
            "swap_percent": 0.0,
            "swap_used_bytes": 0,
            "swap_total_bytes": 0,
            "disk_available_bytes": 6_000,
            "disk_read_bytes": 1_000,
            "disk_write_bytes": 2_000,
            "disk_read_operations": 10,
            "disk_write_operations": 20,
        }
        second = {
            **first,
            "timestamp": "2026-11-08T12:05:00Z",
            "disk_read_bytes": 4_000,
            "disk_write_bytes": 8_000,
        }

        accepted = service.ingest_metrics_payload(
            json.dumps(
                {
                    "schema_version": 2,
                    "source_id": "vps-test",
                    "generated_at": second["timestamp"],
                    "interval_seconds": 300,
                    "host": {
                        "hostname": "vps.example",
                        "ip_address": "192.0.2.10",
                        "os_name": "Ubuntu",
                        "os_version": "24.04",
                        "kernel_version": "6.8.0",
                        "architecture": "x86_64",
                    },
                    "filesystems": [
                        {
                            "mountpoint": "/",
                            "filesystem_type": "ext4",
                            "total_bytes": 10_000,
                            "used_bytes": 4_000,
                            "available_bytes": 6_000,
                            "percent": 40.0,
                            "read_only": False,
                        }
                    ],
                    "network_interfaces": [
                        {
                            "name": "eth0",
                            "status": "up",
                            "mac_address": "00:11:22:33:44:55",
                            "mtu": 1500,
                            "rx_bytes": 1_000,
                            "tx_bytes": 2_000,
                        }
                    ],
                    "samples": [first, second],
                }
            )
        )

        self.assertTrue(accepted)
        self.assertEqual(service.get_metrics()["host"]["hostname"], "vps.example")
        self.assertEqual(
            service.get_metrics()["latest"]["disk_read_bytes_per_second"], 10.0
        )
        self.assertEqual(forwarded[0]["source_id"], "vps-test")

    async def test_activity_command_uses_firmware_payload_shape(self) -> None:
        service = self.service()
        service._set_mqtt_connection("connected")
        service.ingest_status_payload(
            b'{"status":"online","activity":"NORMAL","area":"Lobby",'
            b'"alert":false,"red_led":"OFF","green_led":"ON",'
            b'"buzzer":"OFF","led":"ON"}'
        )
        published: list[dict[str, str]] = []
        service._publish_sync = lambda command: published.append(command)

        result = await service.publish_activity(
            activity="ABNORMAL",
            area="Lobby Utama",
        )

        self.assertEqual(
            published,
            [{"activity": "ABNORMAL", "area": "Lobby Utama"}],
        )
        self.assertEqual(result["baseline_version"], 1)

    async def test_demo_reset_is_published_as_retained_control(self) -> None:
        service = self.service()
        service.settings = replace(service.settings, aws_iot_enabled=True)
        published: list[tuple[str, dict, bool]] = []
        service._publish_payload_sync = (
            lambda topic, payload, retain: published.append((topic, payload, retain))
        )

        result = await service.publish_demo_reset()

        self.assertEqual(published[0][0], service.settings.aws_iot_control_topic)
        self.assertEqual(published[0][1]["action"], "RESET_DEMO")
        self.assertTrue(published[0][2])
        self.assertEqual(result["publication_status"], "published")


if __name__ == "__main__":
    unittest.main()
