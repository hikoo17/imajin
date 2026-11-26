from __future__ import annotations

import os
import unittest
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import httpx
from sqlalchemy import delete

os.environ["AWS_IOT_ENABLED"] = "false"
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["INITIAL_ADMIN_USERNAME"] = "admin"
os.environ["INITIAL_ADMIN_PASSWORD"] = "admin-test-password"
os.environ["INITIAL_EMPLOYEE_USERNAME"] = "pegawai"
os.environ["INITIAL_EMPLOYEE_PASSWORD"] = "employee-test-password"

from database import SessionLocal
from main import app
from models.security import IncidentAuditHistory, SecurityCollectorState, SecurityEvent, SecurityIncident


class StubIotRules:
    def __init__(self) -> None:
        self.payload = None

    async def publish_security_rules(self, payload):
        self.payload = payload


class StubHermesGuidance:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []
        self.provider: str | None = None
        self.model: str | None = None

    async def get_model_catalog(self, *, force_refresh: bool = False) -> dict:
        assert force_refresh
        return {
            "active_provider": "nous",
            "active_model": "retired-model:free",
            "providers": [
                {
                    "id": "nous",
                    "current": True,
                    "models": [
                        {"id": "working-model:free", "free": True, "fast": False}
                    ],
                }
            ],
        }

    async def create_chat_completion(self, messages, *, provider=None, model=None) -> str:
        self.messages = messages
        self.provider = provider
        self.model = model
        return """{
          "summary": "Percobaan SSH berulang terdeteksi dari satu sumber.",
          "actions": [
            "Simpan log autentikasi dan verifikasi apakah sumber dikenal.",
            "Tinjau login berhasil setelah rangkaian kegagalan.",
            "Jika tidak sah, lakukan pembatasan sementara dengan persetujuan admin."
          ],
          "verification": ["Pastikan percobaan berhenti dan akses admin tetap tersedia."],
          "cautions": ["Jangan menghapus bukti atau memblokir tanpa jalur rollback."]
        }"""


@asynccontextmanager
async def security_client(*, role: str = "admin", hermes=None):
    async with app.router.lifespan_context(app):
        with SessionLocal() as db:
            db.execute(delete(IncidentAuditHistory))
            db.execute(delete(SecurityEvent))
            db.execute(delete(SecurityIncident))
            db.execute(delete(SecurityCollectorState))
            db.commit()
        original_iot = app.state.iot
        original_hermes = app.state.hermes
        stub_iot = StubIotRules()
        app.state.iot = stub_iot
        if hermes is not None:
            app.state.hermes = hermes
        transport = httpx.ASGITransport(app=app)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                username, password = {
                    "admin": ("admin", "admin-test-password"),
                    "pegawai": ("pegawai", "employee-test-password"),
                }[role]
                login = await client.post(
                    "/api/auth/login", json={"username": username, "password": password}
                )
                assert login.status_code == 200
                yield client, stub_iot
        finally:
            app.state.iot = original_iot
            app.state.hermes = original_hermes


def event_payload() -> dict:
    return {
        "schema_version": 2,
        "kind": "event",
        "event_uid": "event-security-test-1",
        "collector_id": "vps-test",
        "incident_uid": "incident-security-test-1",
        "rule_id": "ssh-brute-force",
        "event_type": "ssh_auth_failed",
        "source": "ssh-journal",
        "source_ip": "203.0.113.10",
        "username": "root",
        "destination_port": 22,
        "protocol": "tcp",
        "target_service": "ssh",
        "severity": "high",
        "classification": "suspicious",
        "action": "opened",
        "description": "Repeated SSH authentication failures",
        "raw_event": "Failed password=super-secret token=abc123",
        "metadata": {"auth_method": "password"},
        "observed_at": "2026-11-11T12:00:00Z",
    }


def incident_payload() -> dict:
    return {
        "schema_version": 2,
        "kind": "incident",
        "collector_id": "vps-test",
        "incident_uid": "incident-security-test-1",
        "rule_id": "ssh-brute-force",
        "incident_type": "ssh_brute_force",
        "title": "Repeated SSH authentication failures",
        "description": "Five failures from one source in five minutes.",
        "severity": "high",
        "source_ip": "203.0.113.10",
        "target_service": "ssh",
        "destination_port": 22,
        "occurrences": 5,
        "detection_state": "active",
        "first_detected": "2026-11-11T11:58:00Z",
        "last_detected": "2026-11-11T12:00:00Z",
        "evidence": [{"event_uid": "event-security-test-1"}],
        "recommended_action": "Review SSH evidence.",
        "action": "opened",
        "active_incidents": 1,
        "observed_at": "2026-11-11T12:00:00Z",
    }


class SecurityApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_ingestion_deduplicates_and_admin_can_manage_incident(self) -> None:
        async with security_client() as (client, _):
            service = app.state.security_ingestion
            service.ingest(event_payload())
            service.ingest(event_payload())
            service.ingest(incident_payload())

            events = await client.get("/api/security/logs")
            incidents = await client.get("/api/security/incidents")
            incident_id = incidents.json()["items"][0]["id"]
            updated = await client.patch(
                f"/api/security/incidents/{incident_id}",
                json={"status": "investigating"},
            )
            premature_resolution = await client.patch(
                f"/api/security/incidents/{incident_id}",
                json={"status": "resolved"},
            )
            app.state.security_ingestion.ingest(
                {
                    **incident_payload(),
                    "detection_state": "quiet",
                    "action": "quiet",
                    "last_detected": "2026-11-11T12:06:00Z",
                    "observed_at": "2026-11-11T12:06:00Z",
                }
            )
            resolved = await client.patch(
                f"/api/security/incidents/{incident_id}",
                json={"status": "resolved"},
            )
            detail = await client.get(f"/api/security/incidents/{incident_id}")

        self.assertEqual(events.status_code, 200)
        self.assertEqual(events.json()["total"], 1)
        self.assertNotIn("super-secret", events.json()["items"][0]["raw_event"])
        self.assertNotIn("abc123", events.json()["items"][0]["raw_event"])
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["status"], "investigating")
        self.assertEqual(premature_resolution.status_code, 409)
        self.assertEqual(resolved.status_code, 200)
        self.assertEqual(resolved.json()["status"], "resolved")
        self.assertEqual(resolved.json()["detection_state"], "quiet")
        self.assertEqual(detail.json()["audits"][0]["action"], "status_changed")

    async def test_collector_health_and_overview_are_database_backed(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        current_event = {**event_payload(), "observed_at": now}
        current_incident = {
            **incident_payload(),
            "first_detected": now,
            "last_detected": now,
            "observed_at": now,
        }
        async with security_client() as (client, _):
            app.state.security_ingestion.ingest(
                {
                    "schema_version": 2,
                    "kind": "health",
                    "collector_id": "vps-test",
                    "status": "running",
                    "version": "2.0.0",
                    "started_at": now,
                    "observed_at": now,
                    "sources": [{"id": "ssh-journal", "running": True}],
                    "capabilities": {"cpu_monitoring": True},
                    "snapshot": {"services": []},
                    "diagnostics": {},
                }
            )
            app.state.security_ingestion.ingest(current_event)
            app.state.security_ingestion.ingest(current_incident)
            app.state.security_ingestion.ingest(
                {
                    **current_incident,
                    "incident_uid": "incident-security-test-critical",
                    "rule_id": "firewall-configuration-change",
                    "incident_type": "firewall_configuration_change",
                    "title": "Unexpected firewall configuration change",
                    "severity": "critical",
                    "source_ip": None,
                    "target_service": "ufw",
                }
            )
            health = await client.get("/api/security/health")
            overview = await client.get("/api/security/overview")

        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")
        self.assertTrue(health.json()["collectors"][0]["online"])
        self.assertEqual(overview.status_code, 200)
        self.assertGreaterEqual(overview.json()["failed_ssh_attempts"], 1)
        self.assertNotIn("recent_events", overview.json())
        self.assertEqual(overview.json()["active_incidents"], 2)
        self.assertEqual(overview.json()["contained_incidents"], 0)
        self.assertEqual(overview.json()["uncontained_incidents"], 2)
        self.assertEqual(overview.json()["critical_threats"], 1)
        self.assertEqual(
            overview.json()["priority_incident"]["incident_uid"],
            "incident-security-test-critical",
        )

    async def test_active_incident_guidance_is_generated_by_hermes(self) -> None:
        hermes = StubHermesGuidance()
        async with security_client(hermes=hermes) as (client, _):
            app.state.security_ingestion.ingest(incident_payload())
            incidents = await client.get("/api/security/incidents")
            incident_id = incidents.json()["items"][0]["id"]
            response = await client.post(
                f"/api/security/incidents/{incident_id}/guidance"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["generated_by"], "hermes")
        self.assertEqual(response.json()["provider"], "nous")
        self.assertEqual(response.json()["model"], "working-model:free")
        self.assertEqual(len(response.json()["actions"]), 3)
        self.assertEqual(hermes.provider, "nous")
        self.assertEqual(hermes.model, "working-model:free")
        self.assertIn("untrusted telemetry", hermes.messages[0]["content"])
        self.assertIn("INCIDENT_DATA", hermes.messages[1]["content"])
        self.assertNotIn('"evidence":', hermes.messages[1]["content"])

    async def test_fail2ban_containment_marks_incident_safe_and_skips_hermes(self) -> None:
        hermes = StubHermesGuidance()
        now = datetime.now(timezone.utc)
        first_detected = now.replace(microsecond=0)
        last_detected = first_detected
        ban_observed = now.replace(microsecond=500_000)
        async with security_client(hermes=hermes) as (client, _):
            app.state.security_ingestion.ingest(
                {
                    "schema_version": 2,
                    "kind": "health",
                    "collector_id": "vps-test",
                    "status": "running",
                    "version": "2.0.0",
                    "started_at": first_detected.isoformat(),
                    "observed_at": ban_observed.isoformat(),
                    "sources": [{"id": "fail2ban-journal", "running": True}],
                    "capabilities": {},
                    "snapshot": {},
                    "diagnostics": {},
                }
            )
            app.state.security_ingestion.ingest(
                {
                    **incident_payload(),
                    "first_detected": first_detected.isoformat(),
                    "last_detected": last_detected.isoformat(),
                    "observed_at": last_detected.isoformat(),
                }
            )
            app.state.security_ingestion.ingest(
                {
                    "schema_version": 2,
                    "kind": "event",
                    "event_uid": "event-fail2ban-ban-test-1",
                    "collector_id": "vps-test",
                    "incident_uid": None,
                    "rule_id": "parse-fail2ban-ban",
                    "event_type": "fail2ban_ban",
                    "source": "fail2ban-journal",
                    "source_ip": "203.0.113.10",
                    "username": None,
                    "destination_port": None,
                    "protocol": None,
                    "target_service": "ssh",
                    "severity": "medium",
                    "classification": "observed",
                    "action": "observed",
                    "description": "Fail2ban blocked a source address",
                    "raw_event": None,
                    "metadata": {},
                    "observed_at": ban_observed.isoformat(),
                }
            )
            incidents = await client.get("/api/security/incidents")
            incident_id = incidents.json()["items"][0]["id"]
            overview = await client.get("/api/security/overview")
            guidance = await client.post(
                f"/api/security/incidents/{incident_id}/guidance"
            )

        self.assertEqual(overview.status_code, 200)
        self.assertEqual(overview.json()["contained_incidents"], 1)
        self.assertEqual(overview.json()["uncontained_incidents"], 0)
        self.assertEqual(overview.json()["security_status"], "healthy")
        self.assertEqual(
            overview.json()["priority_containment"]["method"], "fail2ban"
        )
        self.assertEqual(guidance.status_code, 409)
        self.assertEqual(hermes.messages, [])

    async def test_mikrotik_incident_and_firewall_containment_are_visible(self) -> None:
        observed_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        async with security_client() as (client, _):
            app.state.security_ingestion.ingest(
                {
                    **event_payload(),
                    "event_uid": "event-mikrotik-drop-test-1",
                    "collector_id": "mikrotik-edge-01",
                    "incident_uid": "incident-mikrotik-scan-test-1",
                    "rule_id": "mikrotik-port-scan",
                    "event_type": "mikrotik_firewall_drop",
                    "source": "mikrotik-firewall",
                    "destination_port": 8291,
                    "target_service": "winbox",
                    "description": "MikroTik firewall dropped an inbound connection",
                    "observed_at": observed_at,
                }
            )
            app.state.security_ingestion.ingest(
                {
                    **incident_payload(),
                    "collector_id": "mikrotik-edge-01",
                    "incident_uid": "incident-mikrotik-scan-test-1",
                    "rule_id": "mikrotik-port-scan",
                    "incident_type": "mikrotik_port_scan",
                    "title": "MikroTik blocked attempts across multiple ports",
                    "target_service": "winbox",
                    "destination_port": 8291,
                    "first_detected": observed_at,
                    "last_detected": observed_at,
                    "observed_at": observed_at,
                }
            )
            logs = await client.get(
                "/api/security/logs", params={"source": "mikrotik-firewall"}
            )
            overview = await client.get("/api/security/overview")
            rules = await client.get("/api/security/rules")

        self.assertEqual(logs.status_code, 200)
        self.assertEqual(logs.json()["items"][0]["collector_id"], "mikrotik-edge-01")
        self.assertEqual(
            overview.json()["priority_containment"]["method"],
            "mikrotik_firewall",
        )
        self.assertIn(
            "mikrotik-port-scan",
            {rule["id"] for rule in rules.json()},
        )

    async def test_rule_update_publishes_only_fixed_schema_snapshot(self) -> None:
        async with security_client() as (client, iot):
            response = await client.patch(
                "/api/security/rules/ssh-brute-force",
                json={"enabled": False, "threshold": 7},
            )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["enabled"])
        self.assertEqual(iot.payload["action"], "SYNC_RULES")
        self.assertTrue(all(set(item) == {
            "id", "enabled", "threshold", "time_window_seconds", "sustained_seconds", "severity"
        } for item in iot.payload["rules"]))

    async def test_employee_cannot_access_security_endpoints(self) -> None:
        async with security_client(role="pegawai") as (client, _):
            overview = await client.get("/api/security/overview")
            rules = await client.get("/api/security/rules")
            incidents = await client.get("/api/security/incidents")
            guidance = await client.post("/api/security/incidents/1/guidance")

        self.assertEqual(overview.status_code, 403)
        self.assertEqual(rules.status_code, 403)
        self.assertEqual(incidents.status_code, 403)
        self.assertEqual(guidance.status_code, 403)


if __name__ == "__main__":
    unittest.main()
