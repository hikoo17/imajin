from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from security_monitor.config import HostMonitorConfig, load_config
from security_monitor.detector import DetectionEngine
from security_monitor.events import EventParser, SecurityEvent, event_uid
from security_monitor.mikrotik import (
    parse_routeros_security_output,
    routeros_security_event,
)
from security_monitor.monitor import VpsSecurityMonitor


CONFIG_PATH = Path(__file__).resolve().parents[1] / "config.example.json"


class FakePublisher:
    def __init__(self) -> None:
        self.security: list[tuple[dict, bool]] = []
        self.commands: list[tuple[str, str]] = []

    def publish_security(self, payload: dict, *, retain: bool = False) -> None:
        self.security.append((dict(payload), retain))

    def publish_activity(self, activity: str, area: str) -> None:
        self.commands.append((activity, area))

    def close(self) -> None:
        pass


class StructuredDetectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config(CONFIG_PATH)

    def test_ssh_events_are_parsed_and_five_failures_open_one_incident(self) -> None:
        parser = EventParser(self.config.rules)
        engine = DetectionEngine(self.config.detection_rules)
        changes = []
        for second in range(5):
            events = parser.parse(
                "ssh-journal",
                "Failed password for invalid user demo from 203.0.113.10 port 2222 ssh2",
                float(second),
            )
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0].username, "demo")
            changes.extend(engine.process(events[0]))

        opened = [change for change in changes if change.action == "opened"]
        self.assertEqual(len(opened), 1)
        self.assertEqual(opened[0].incident.rule_id, "ssh-brute-force")
        self.assertEqual(opened[0].incident.occurrences, 5)

    def test_successful_ssh_login_and_authentication_method_are_collected(self) -> None:
        events = EventParser(self.config.rules).parse(
            "ssh-journal",
            "Accepted publickey for ubuntu from 198.51.100.8 port 42000 ssh2",
            100.0,
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "ssh_auth_success")
        self.assertEqual(events[0].metadata["auth_method"], "publickey")
        self.assertEqual(events[0].source_ip, "198.51.100.8")

    def test_port_scan_requires_distinct_firewall_destination_ports(self) -> None:
        engine = DetectionEngine(self.config.detection_rules)
        changes = []
        for index in range(20):
            changes.extend(
                engine.process(
                    SecurityEvent(
                        event_uid=event_uid("same-port", index),
                        event_type="firewall_block",
                        source="kernel-journal",
                        severity="low",
                        classification="observed",
                        description="UFW block",
                        observed_at=float(index),
                        source_ip="192.0.2.30",
                        destination_port=22,
                        protocol="tcp",
                    )
                )
            )
        self.assertFalse(any(item.incident.rule_id == "suspicious-port-scan" for item in changes))

        for offset, port in enumerate(range(1000, 1010), start=21):
            changes.extend(
                engine.process(
                    SecurityEvent(
                        event_uid=event_uid("different-port", port),
                        event_type="firewall_block",
                        source="kernel-journal",
                        severity="low",
                        classification="observed",
                        description="UFW block",
                        observed_at=float(offset),
                        source_ip="192.0.2.30",
                        destination_port=port,
                        protocol="tcp",
                    )
                )
            )
        self.assertTrue(
            any(
                item.action == "opened" and item.incident.rule_id == "suspicious-port-scan"
                for item in changes
            )
        )

    def test_cpu_must_remain_above_threshold_for_sustained_period(self) -> None:
        engine = DetectionEngine(self.config.detection_rules)
        changes = []
        for observed_at in range(0, 301, 15):
            changes.extend(
                engine.process(
                    SecurityEvent(
                        event_uid=event_uid("cpu", observed_at),
                        event_type="host_cpu_sample",
                        source="procfs",
                        severity="info",
                        classification="observed",
                        description="CPU sample",
                        observed_at=float(observed_at),
                        metadata={"value": 95.0},
                        persist=False,
                    )
                )
            )
        self.assertTrue(
            any(item.action == "opened" and item.incident.rule_id == "abnormal-cpu-usage" for item in changes)
        )

        interrupted = DetectionEngine(self.config.detection_rules)
        interrupted_changes = []
        for observed_at, value in ((0, 95), (150, 50), (300, 95), (450, 95)):
            interrupted_changes.extend(
                interrupted.process(
                    SecurityEvent(
                        event_uid=event_uid("interrupted", observed_at),
                        event_type="host_cpu_sample",
                        source="procfs",
                        severity="info",
                        classification="observed",
                        description="CPU sample",
                        observed_at=float(observed_at),
                        metadata={"value": value},
                        persist=False,
                    )
                )
            )
        self.assertFalse(
            any(item.incident.rule_id == "abnormal-cpu-usage" for item in interrupted_changes)
        )

    def test_auth_sequence_service_failure_and_firewall_change_rules(self) -> None:
        engine = DetectionEngine(self.config.detection_rules)
        changes = []
        for index in range(3):
            changes.extend(
                engine.process(
                    SecurityEvent(
                        event_uid=event_uid("auth-failure", index),
                        event_type="ssh_auth_failed",
                        source="ssh-journal",
                        severity="low",
                        classification="observed",
                        description="SSH failure",
                        observed_at=float(index),
                        source_ip="198.51.100.70",
                        username="ubuntu",
                    )
                )
            )
        changes.extend(
            engine.process(
                SecurityEvent(
                    event_uid=event_uid("auth-success"),
                    event_type="ssh_auth_success",
                    source="ssh-journal",
                    severity="info",
                    classification="observed",
                    description="SSH success",
                    observed_at=4.0,
                    source_ip="198.51.100.70",
                    username="ubuntu",
                )
            )
        )
        changes.extend(
            engine.process(
                SecurityEvent(
                    event_uid=event_uid("service-failure"),
                    event_type="service_inactive",
                    source="systemd",
                    severity="high",
                    classification="anomaly",
                    description="Service inactive",
                    observed_at=10.0,
                    target_service="ssh.service",
                )
            )
        )
        changes.extend(
            engine.process(
                SecurityEvent(
                    event_uid=event_uid("firewall-change"),
                    event_type="firewall_config_changed",
                    source="ufw-config",
                    severity="high",
                    classification="anomaly",
                    description="Firewall changed",
                    observed_at=11.0,
                    target_service="ufw",
                )
            )
        )

        opened_rules = {
            item.incident.rule_id for item in changes if item.action == "opened"
        }
        self.assertIn("suspicious-authentication", opened_rules)
        self.assertIn("critical-service-failure", opened_rules)
        self.assertIn("firewall-configuration-change", opened_rules)

    def test_rule_sync_changes_runtime_threshold_without_shell_execution(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            config = replace(
                self.config,
                state_file=state,
                cursor_dir=Path(directory) / "cursors",
                host_monitor=HostMonitorConfig(enabled=False),
            )
            publisher = FakePublisher()
            monitor = VpsSecurityMonitor(config, publisher)  # type: ignore[arg-type]
            rules = monitor.engine.rule_snapshot()
            for rule in rules:
                if rule["id"] == "ssh-brute-force":
                    rule["threshold"] = 7
            request = {
                "schema_version": 2,
                "action": "SYNC_RULES",
                "request_id": str(uuid4()),
                "requested_at": datetime.fromtimestamp(100, timezone.utc).isoformat(),
                "rules": rules,
            }

            applied = monitor.process_control(json.dumps(request).encode(), now=101)

        self.assertTrue(applied)
        self.assertEqual(monitor.engine.rules["ssh-brute-force"].threshold, 7)
        self.assertTrue(any(item[0].get("kind") == "rule_ack" for item in publisher.security))

    def test_pre_threshold_window_survives_collector_restart(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            config = replace(
                self.config,
                state_file=state,
                cursor_dir=Path(directory) / "cursors",
                host_monitor=HostMonitorConfig(enabled=False),
            )
            first = VpsSecurityMonitor(config, FakePublisher())  # type: ignore[arg-type]
            for second in range(4):
                first.process_line(
                    "ssh-journal",
                    "Failed password for demo from 203.0.113.44 port 22 ssh2",
                    float(100 + second),
                )
            first._save_state(104, force=True)

            second_publisher = FakePublisher()
            second = VpsSecurityMonitor(config, second_publisher)  # type: ignore[arg-type]
            second.initialize(now=105)
            changes = second.process_line(
                "ssh-journal",
                "Failed password for demo from 203.0.113.44 port 22 ssh2",
                105.0,
            )

        self.assertTrue(
            any(item.action == "opened" and item.incident.rule_id == "ssh-brute-force" for item in changes)
        )

    def test_routeros_logs_are_normalized_only_for_expected_security_evidence(self) -> None:
        mikrotik = replace(
            self.config.mikrotik,
            enabled=True,
            security_enabled=True,
        )
        raw = "VISTRA_SECURITY_LOGS=" + json.dumps(
            [
                {
                    ".id": "*1",
                    "time": "10:00:00",
                    "topics": "system,error,critical",
                    "message": (
                        "login failure for user admin from 203.0.113.7 via winbox"
                    ),
                },
                {
                    ".id": "*2",
                    "time": "10:00:01",
                    "topics": "firewall,info",
                    "message": (
                        "VISTRA-DROP input: in:ether1 out:(unknown 0), "
                        "connection-state:new, proto TCP (SYN), "
                        "198.51.100.2:50000->192.0.2.1:8291, len 60"
                    ),
                },
                {
                    ".id": "*3",
                    "time": "10:00:02",
                    "topics": "firewall,info",
                    "message": (
                        "UNREVIEWED input: in:ether1, proto TCP, "
                        "198.51.100.3:50001->192.0.2.1:22, len 60"
                    ),
                },
            ],
            separators=(",", ":"),
        )

        records = parse_routeros_security_output(
            raw,
            firewall_prefixes=mikrotik.firewall_log_prefixes,
        )
        events = [
            routeros_security_event(record, config=mikrotik, observed_at=100.0)
            for record in records
        ]

        self.assertEqual(len(records), 2)
        self.assertEqual(events[0].event_type, "mikrotik_auth_failed")
        self.assertEqual(events[0].source_ip, "203.0.113.7")
        self.assertEqual(events[1].event_type, "mikrotik_firewall_drop")
        self.assertEqual(events[1].destination_port, 8291)
        self.assertEqual(events[1].target_service, "winbox")

    def test_mikrotik_failures_use_a_distinct_collector_and_open_incident(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config = replace(
                self.config,
                state_file=Path(directory) / "state.json",
                cursor_dir=Path(directory) / "cursors",
                host_monitor=HostMonitorConfig(enabled=False),
                mikrotik=replace(
                    self.config.mikrotik,
                    enabled=True,
                    security_enabled=True,
                    security_start_at_end=False,
                ),
            )
            publisher = FakePublisher()
            monitor = VpsSecurityMonitor(config, publisher)  # type: ignore[arg-type]
            records = [
                {
                    "id": f"*{index}",
                    "time": f"10:00:0{index}",
                    "topics": "system,error,critical",
                    "message": (
                        "login failure for user admin from 203.0.113.9 via winbox"
                    ),
                }
                for index in range(5)
            ]

            changes = monitor.process_mikrotik_logs(records, 100.0)

        self.assertTrue(
            any(
                item.action == "opened"
                and item.incident.rule_id == "mikrotik-login-brute-force"
                for item in changes
            )
        )
        published = [payload for payload, _ in publisher.security]
        self.assertTrue(published)
        self.assertTrue(
            all(
                payload["collector_id"] == "mikrotik-edge-01"
                for payload in published
            )
        )
        self.assertEqual(
            sum(payload.get("kind") == "event" for payload in published),
            5,
        )

    def test_mikrotik_port_scan_requires_distinct_logged_drop_ports(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config = replace(
                self.config,
                state_file=Path(directory) / "state.json",
                cursor_dir=Path(directory) / "cursors",
                host_monitor=HostMonitorConfig(enabled=False),
                mikrotik=replace(
                    self.config.mikrotik,
                    enabled=True,
                    security_enabled=True,
                    security_start_at_end=False,
                ),
            )
            monitor = VpsSecurityMonitor(config, FakePublisher())  # type: ignore[arg-type]
            records = [
                {
                    "id": f"*{index}",
                    "time": f"10:00:{index:02d}",
                    "topics": "firewall,info",
                    "message": (
                        "VISTRA-DROP input: in:ether1, proto TCP (SYN), "
                        f"198.51.100.20:{50_000 + index}->192.0.2.1:{1_000 + index}, "
                        "len 60"
                    ),
                }
                for index in range(10)
            ]

            changes = monitor.process_mikrotik_logs(records, 200.0)

        opened_rules = {
            item.incident.rule_id for item in changes if item.action == "opened"
        }
        self.assertIn("mikrotik-port-scan", opened_rules)
        self.assertNotIn("mikrotik-firewall-flood", opened_rules)

    def test_mikrotik_existing_logs_are_baselined_and_not_replayed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config = replace(
                self.config,
                state_file=Path(directory) / "state.json",
                cursor_dir=Path(directory) / "cursors",
                host_monitor=HostMonitorConfig(enabled=False),
                mikrotik=replace(
                    self.config.mikrotik,
                    enabled=True,
                    security_enabled=True,
                    security_start_at_end=True,
                ),
            )
            publisher = FakePublisher()
            monitor = VpsSecurityMonitor(config, publisher)  # type: ignore[arg-type]

            def failure(index: int) -> dict[str, str]:
                return {
                    "id": f"*{index}",
                    "time": f"10:00:{index:02d}",
                    "topics": "system,error,critical",
                    "message": (
                        "login failure for user admin from 203.0.113.30 via winbox"
                    ),
                }

            existing = [failure(index) for index in range(5)]
            self.assertEqual(monitor.process_mikrotik_logs(existing, 100.0), [])

            publisher = FakePublisher()
            monitor = VpsSecurityMonitor(config, publisher)  # type: ignore[arg-type]
            monitor.initialize(now=101.0)
            self.assertEqual(monitor.process_mikrotik_logs(existing, 101.0), [])

            changes = monitor.process_mikrotik_logs(
                existing + [failure(index) for index in range(5, 10)],
                102.0,
            )

        self.assertTrue(
            any(
                item.action == "opened"
                and item.incident.rule_id == "mikrotik-login-brute-force"
                for item in changes
            )
        )
        published = [payload for payload, _ in publisher.security]
        self.assertEqual(
            sum(payload.get("kind") == "event" for payload in published),
            5,
        )


if __name__ == "__main__":
    unittest.main()
