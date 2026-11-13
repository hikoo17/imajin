from __future__ import annotations

import os
import unittest
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import delete, select

os.environ["AWS_IOT_ENABLED"] = "false"
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["INITIAL_ADMIN_USERNAME"] = "admin"
os.environ["INITIAL_ADMIN_PASSWORD"] = "admin-test-password"
os.environ["INITIAL_EMPLOYEE_USERNAME"] = "pegawai"
os.environ["INITIAL_EMPLOYEE_PASSWORD"] = "employee-test-password"

from database import SessionLocal
from main import app
from models.monitoring import VpsHostState, VpsMetric


def sample(timestamp: datetime, *, cpu: float = 25.0, network_rx: int = 1_000) -> dict:
    return {
        "timestamp": timestamp.isoformat(),
        "cpu_percent": cpu,
        "cpu_count": 2,
        "cpu_per_core_percent": [cpu, cpu],
        "memory_percent": 50.0,
        "memory_total_bytes": 4_000,
        "memory_used_bytes": 2_000,
        "memory_available_bytes": 2_000,
        "memory_cached_bytes": 500,
        "memory_buffers_bytes": 100,
        "swap_percent": 0.0,
        "swap_total_bytes": 0,
        "swap_used_bytes": 0,
        "disk_percent": 40.0,
        "disk_used_bytes": 4_000,
        "disk_available_bytes": 6_000,
        "disk_total_bytes": 10_000,
        "disk_read_bytes": 10_000,
        "disk_write_bytes": 20_000,
        "disk_read_bytes_per_second": 5.0,
        "disk_write_bytes_per_second": 10.0,
        "disk_read_operations": 10,
        "disk_write_operations": 20,
        "load_1": 0.5,
        "load_5": 0.4,
        "load_15": 0.3,
        "network_rx_bytes": network_rx,
        "network_tx_bytes": 2_000,
        "network_rx_bytes_per_second": 10.0,
        "network_tx_bytes_per_second": 5.0,
        "uptime_seconds": 3_600,
        "process_count": 100,
    }


def snapshot(samples: list[dict]) -> dict:
    return {
        "source_id": "vps-test",
        "schema_version": 2,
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
                "rx_bytes": samples[-1]["network_rx_bytes"],
                "tx_bytes": samples[-1]["network_tx_bytes"],
            }
        ],
        "latest": samples[-1],
        "history": samples,
    }


@asynccontextmanager
async def vps_client(*, role: str = "admin"):
    async with app.router.lifespan_context(app):
        with SessionLocal() as db:
            db.execute(delete(VpsMetric))
            db.execute(delete(VpsHostState))
            db.commit()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            username, password = {
                "admin": ("admin", "admin-test-password"),
                "pegawai": ("pegawai", "employee-test-password"),
            }[role]
            login = await client.post(
                "/api/auth/login", json={"username": username, "password": password}
            )
            assert login.status_code == 200
            yield client


class VpsMonitoringApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_overview_is_persistent_and_health_is_rule_based(self) -> None:
        now = datetime.now(timezone.utc).replace(microsecond=654321)
        async with vps_client() as client:
            app.state.vps_monitoring.ingest(snapshot([sample(now, cpu=96.0)]))
            app.state.vps_monitoring.ingest(snapshot([sample(now, cpu=96.0)]))
            response = await client.get("/api/vps/overview")

            with SessionLocal() as db:
                stored = db.scalar(
                    select(VpsMetric).where(VpsMetric.source_id == "vps-test")
                )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["availability"], "online")
        self.assertEqual(payload["host"]["hostname"], "vps.example")
        self.assertEqual(payload["latest"]["cpu_per_core_percent"], [96.0, 96.0])
        self.assertEqual(payload["health"]["status"], "critical")
        self.assertIn("high_cpu", [item["code"] for item in payload["health"]["reasons"]])
        self.assertEqual(stored.observed_at.microsecond, 0)

    async def test_history_supports_periods_and_bounded_aggregation(self) -> None:
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        samples = [
            sample(now - timedelta(minutes=10), cpu=20.0),
            sample(now - timedelta(minutes=5), cpu=40.0, network_rx=4_000),
        ]
        async with vps_client() as client:
            app.state.vps_monitoring.ingest(snapshot(samples))
            response = await client.get("/api/vps/metrics", params={"period": "30d"})

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["aggregated"])
        self.assertEqual(payload["bucket_seconds"], 3600)
        self.assertGreaterEqual(len(payload["samples"]), 1)
        self.assertEqual(sum(item["sample_count"] for item in payload["samples"]), 2)

    async def test_employee_has_read_only_vps_access(self) -> None:
        async with vps_client(role="pegawai") as client:
            overview = await client.get("/api/vps/overview")
            invalid_period = await client.get(
                "/api/vps/metrics", params={"period": "forever"}
            )

        self.assertEqual(overview.status_code, 200)
        self.assertEqual(overview.json()["availability"], "unknown")
        self.assertEqual(invalid_period.status_code, 422)


if __name__ == "__main__":
    unittest.main()
