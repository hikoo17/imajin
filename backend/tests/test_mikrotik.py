from __future__ import annotations

import json
import os
import unittest
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import delete, func, select

os.environ["AWS_IOT_ENABLED"] = "false"
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["INITIAL_ADMIN_USERNAME"] = "admin"
os.environ["INITIAL_ADMIN_PASSWORD"] = "admin-test-password"
os.environ["INITIAL_EMPLOYEE_USERNAME"] = "pegawai"
os.environ["INITIAL_EMPLOYEE_PASSWORD"] = "employee-test-password"

from database import SessionLocal
from main import app
from models.monitoring import MikrotikDeviceState, MikrotikMetric


def metric(timestamp: datetime, *, rx_bytes: int = 1_000, cpu: float = 4.0) -> dict:
    return {
        "timestamp": timestamp.isoformat(),
        "cpu_percent": cpu,
        "memory_percent": 14.0,
        "memory_used_bytes": 72_000_000,
        "memory_total_bytes": 512_000_000,
        "storage_percent": 83.0,
        "storage_used_bytes": 13_280_000,
        "storage_total_bytes": 16_000_000,
        "temperature_celsius": 65.0,
        "uptime_seconds": 32_400,
        "network_rx_bytes": rx_bytes,
        "network_tx_bytes": 2_000,
        "active_connections": 7,
        "connected_devices": 1,
        "running_interfaces": 3,
        "interface_count": 28,
        "interface_errors": 0,
        "interface_drops": 2,
    }


def payload(samples: list[dict]) -> dict:
    return {
        "schema_version": 1,
        "source_id": "mikrotik-test",
        "generated_at": samples[-1]["timestamp"],
        "interval_seconds": 60,
        "device": {
            "identity": "MikroTik",
            "model": "CRS326-24G-2S+",
            "routeros_version": "7.25.1",
            "architecture": "arm",
            "cpu_count": 2,
            "source_id": "mikrotik-test",
            "missing_traffic_interfaces": [],
        },
        "interfaces": [
            {
                "name": "ether1",
                "type": "ether",
                "running": True,
                "disabled": False,
                "slave": False,
                "rx_bytes": samples[-1]["network_rx_bytes"],
                "tx_bytes": samples[-1]["network_tx_bytes"],
                "rx_packets": 100,
                "tx_packets": 50,
                "rx_drops": 0,
                "tx_drops": 0,
                "tx_queue_drops": 0,
                "rx_errors": 0,
                "tx_errors": 0,
            }
        ],
        "services": [
            {"name": "ssh", "port": 22, "protocol": "tcp", "disabled": False},
            {"name": "telnet", "port": 23, "protocol": "tcp", "disabled": False},
        ],
        "samples": samples,
    }


@asynccontextmanager
async def client(*, role: str = "admin"):
    async with app.router.lifespan_context(app):
        with SessionLocal() as db:
            db.execute(delete(MikrotikMetric))
            db.execute(delete(MikrotikDeviceState))
            db.commit()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as api:
            username, password = {
                "admin": ("admin", "admin-test-password"),
                "pegawai": ("pegawai", "employee-test-password"),
            }[role]
            login = await api.post(
                "/api/auth/login", json={"username": username, "password": password}
            )
            assert login.status_code == 200
            yield api


class MikrotikMonitoringTests(unittest.IsolatedAsyncioTestCase):
    async def test_valid_telemetry_is_persisted_and_explained(self) -> None:
        now = datetime.now(timezone.utc).replace(microsecond=123456)
        samples = [
            metric(now - timedelta(minutes=1), rx_bytes=1_000),
            metric(now, rx_bytes=7_000),
        ]
        async with client() as api:
            accepted = app.state.mikrotik_monitoring.ingest_payload(
                json.dumps(payload(samples))
            )
            accepted_again = app.state.mikrotik_monitoring.ingest_payload(
                json.dumps(payload(samples))
            )
            overview = await api.get("/api/mikrotik/overview")

            with SessionLocal() as db:
                stored_count = db.scalar(select(func.count()).select_from(MikrotikMetric))
                stored_latest = db.scalar(
                    select(MikrotikMetric).order_by(MikrotikMetric.observed_at.desc())
                )

        self.assertTrue(accepted)
        self.assertTrue(accepted_again)
        self.assertEqual(stored_count, 2)
        self.assertEqual(stored_latest.observed_at.microsecond, 0)
        self.assertEqual(overview.status_code, 200)
        body = overview.json()
        self.assertEqual(body["availability"], "online")
        self.assertEqual(body["device"]["model"], "CRS326-24G-2S+")
        self.assertEqual(body["latest"]["network_rx_bytes_per_second"], 100.0)
        self.assertEqual(body["health"]["status"], "degraded")
        self.assertIn(
            "plaintext_management_enabled",
            [item["code"] for item in body["health"]["reasons"]],
        )

    async def test_history_is_aggregated_and_employee_can_read(self) -> None:
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        samples = [
            metric(now - timedelta(minutes=1), cpu=10),
            metric(now, rx_bytes=2_000, cpu=20),
        ]
        samples[1]["active_connections"] = 5
        async with client(role="pegawai") as api:
            app.state.mikrotik_monitoring.ingest_payload(json.dumps(payload(samples)))
            response = await api.get(
                "/api/mikrotik/metrics", params={"period": "30d"}
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["aggregated"])
        self.assertEqual(sum(item["sample_count"] for item in body["samples"]), 2)
        self.assertIsInstance(body["samples"][0]["active_connections"], int)

    async def test_missing_configuration_is_explicit(self) -> None:
        async with client(role="pegawai") as api:
            response = await api.get("/api/mikrotik/overview")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["configuration_required"])
        self.assertEqual(response.json()["availability"], "unknown")

    async def test_invalid_telemetry_is_rejected(self) -> None:
        now = datetime.now(timezone.utc)
        invalid = payload([metric(now)])
        invalid["interfaces"][0]["running"] = "yes"

        async with client():
            accepted = app.state.mikrotik_monitoring.ingest_payload(
                json.dumps(invalid)
            )

        self.assertFalse(accepted)


if __name__ == "__main__":
    unittest.main()
