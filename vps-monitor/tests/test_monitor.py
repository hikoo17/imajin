from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from security_monitor.config import (
    AwsConfig,
    ConfigError,
    MikrotikConfig,
    MonitorConfig,
    RuleConfig,
    SourceConfig,
    load_config,
)
from security_monitor.engine import RuleEngine
from security_monitor.metrics import (
    MAX_PUBLISH_PAYLOAD_BYTES,
    calculate_cpu_percent,
    metrics_snapshot,
    parse_diskstats,
    parse_meminfo,
    parse_network_totals,
    update_metrics_history,
)
from security_monitor.service import SecurityMonitor
from security_monitor.publisher import AwsIotPublisher
from security_monitor.mikrotik import (
    ROUTEROS_SECURITY_COMMAND,
    ROUTEROS_SNAPSHOT_COMMAND,
    collect_routeros_snapshot,
    collect_routeros_security_logs,
    mikrotik_metrics_snapshot,
    parse_routeros_duration,
    parse_routeros_snapshot,
    update_mikrotik_history,
)


def vps_metric_sample(timestamp: str, *, cpu_percent: float = 25.0) -> dict:
    return {
        "timestamp": timestamp,
        "cpu_percent": cpu_percent,
        "cpu_count": 2,
        "memory_percent": 50.0,
        "memory_total_bytes": 4_000,
        "memory_used_bytes": 2_000,
        "memory_cached_bytes": 500,
        "disk_percent": 40.0,
        "disk_used_bytes": 4_000,
        "disk_total_bytes": 10_000,
        "load_1": 0.5,
        "load_5": 0.4,
        "load_15": 0.3,
        "network_rx_bytes": 1_000,
        "network_tx_bytes": 2_000,
        "uptime_seconds": 3_600,
        "process_count": 100,
    }


def ssh_rule(*, threshold: int = 3, cooldown: float = 30) -> RuleConfig:
    return RuleConfig(
        rule_id="ssh-failed-login",
        sources=("journal",),
        pattern=r"Failed password.*from (?P<source_ip>[0-9.]+)",
        ignore_case=True,
        group_by="source_ip",
        area="VPS-SSH",
        event_type="ssh_bruteforce",
        severity="high",
        threshold=threshold,
        window_seconds=60,
        cooldown_seconds=cooldown,
        message="Repeated SSH authentication failures",
    )


class FakePublisher:
    def __init__(self) -> None:
        self.commands: list[tuple[str, str]] = []
        self.events: list[dict] = []
        self.metrics: list[dict] = []

    def publish_activity(self, activity: str, area: str) -> None:
        self.commands.append((activity, area))

    def publish_event(self, event: dict) -> None:
        self.events.append(dict(event))

    def publish_metrics(self, metrics: dict) -> None:
        self.metrics.append(dict(metrics))


class RuleEngineTests(unittest.TestCase):
    def test_threshold_is_grouped_by_source_ip(self) -> None:
        engine = RuleEngine((ssh_rule(),))

        self.assertEqual(
            engine.process("journal", "Failed password for root from 203.0.113.10", 1),
            [],
        )
        engine.process("journal", "Failed password for root from 203.0.113.11", 2)
        engine.process("journal", "Failed password for root from 203.0.113.10", 3)
        opened = engine.process(
            "journal", "Failed password for root from 203.0.113.10", 4
        )

        self.assertEqual(len(opened), 1)
        self.assertEqual(opened[0].source_ip, "203.0.113.10")
        self.assertEqual(opened[0].observed_count, 3)

    def test_incident_expires_after_quiet_period(self) -> None:
        engine = RuleEngine((ssh_rule(threshold=1, cooldown=10),))
        engine.process("journal", "Failed password from 203.0.113.10", 100)

        self.assertEqual(engine.expire(109), [])
        self.assertEqual(len(engine.expire(111)), 1)
        self.assertIsNone(engine.primary_incident())


class SecurityMonitorTests(unittest.TestCase):
    def monitor_config(self, state_file: Path) -> MonitorConfig:
        return MonitorConfig(
            aws=AwsConfig(
                region="us-east-1",
                endpoint="example-ats.iot.us-east-1.amazonaws.com",
                client_id="vistra-security-monitor-test",
                command_topic="monitoring/esp8266/command",
                alert_topic="monitoring/security/alert",
                control_topic="monitoring/security/control",
                metrics_topic="monitoring/vps/metrics",
                dry_run=True,
            ),
            sources=(
                SourceConfig(source_id="journal", source_type="journal"),
            ),
            rules=(ssh_rule(threshold=2, cooldown=10),),
            normal_area="VPS",
            state_file=state_file,
            metrics_history_file=state_file.with_name("metrics-history.json"),
            metrics_history_limit=288,
        )

    def test_monitor_publishes_abnormal_then_normal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            publisher = FakePublisher()
            monitor = SecurityMonitor(
                self.monitor_config(Path(directory) / "state.json"),
                publisher,  # type: ignore[arg-type]
            )
            monitor.initialize(now=100)
            monitor.process_line("journal", "Failed password from 203.0.113.10", 101)
            monitor.process_line("journal", "Failed password from 203.0.113.10", 102)
            monitor.expire_incidents(113)

        self.assertEqual(
            publisher.commands,
            [("NORMAL", "VPS"), ("ABNORMAL", "VPS-SSH"), ("NORMAL", "VPS")],
        )
        self.assertEqual(publisher.events[1]["action"], "OPENED")
        self.assertEqual(publisher.events[1]["source_ip"], "203.0.113.10")
        self.assertEqual(publisher.events[-1]["action"], "CLEARED")

    def test_active_incident_is_restored(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            state_file = Path(directory) / "state.json"
            config = self.monitor_config(state_file)
            first_publisher = FakePublisher()
            first = SecurityMonitor(config, first_publisher)  # type: ignore[arg-type]
            first.initialize(now=100)
            first.process_line("journal", "Failed password from 203.0.113.10", 101)
            first.process_line("journal", "Failed password from 203.0.113.10", 102)

            second_publisher = FakePublisher()
            second = SecurityMonitor(config, second_publisher)  # type: ignore[arg-type]
            second.initialize(now=105)

        self.assertEqual(second_publisher.commands, [("ABNORMAL", "VPS-SSH")])
        self.assertEqual(second_publisher.events[0]["action"], "STATE")

    def test_demo_reset_clears_incident_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            publisher = FakePublisher()
            monitor = SecurityMonitor(
                self.monitor_config(Path(directory) / "state.json"),
                publisher,  # type: ignore[arg-type]
            )
            monitor.initialize(now=100)
            monitor.process_line("journal", "Failed password from 203.0.113.10", 101)
            monitor.process_line("journal", "Failed password from 203.0.113.10", 102)
            request = {
                "action": "RESET_DEMO",
                "request_id": str(uuid4()),
                "requested_at": datetime.fromtimestamp(103, timezone.utc).isoformat(),
            }
            encoded = json.dumps(request).encode()

            self.assertTrue(monitor.process_control(encoded, now=103))
            self.assertFalse(monitor.process_control(encoded, now=104))

        self.assertEqual(publisher.commands[-1], ("NORMAL", "VPS"))
        self.assertEqual(publisher.events[-1]["event_type"], "demo_reset")
        self.assertEqual(monitor.engine.active_incidents(), [])


class ConfigurationTests(unittest.TestCase):
    def test_example_configuration_is_valid(self) -> None:
        path = Path(__file__).resolve().parents[1] / "config.example.json"
        config = load_config(path)

        self.assertGreaterEqual(len(config.rules), 8)
        self.assertEqual(config.aws.alert_topic, "monitoring/security/alert")
        self.assertEqual(config.aws.control_topic, "monitoring/security/control")
        self.assertEqual(config.aws.metrics_topic, "monitoring/vps/metrics")
        self.assertEqual(config.metrics_history_limit, 288)
        self.assertEqual(config.metrics_source_id, "vps")
        self.assertTrue(config.mikrotik.security_enabled)
        self.assertEqual(config.mikrotik.security_poll_interval_seconds, 15)
        self.assertEqual(config.mikrotik.firewall_log_prefixes, ("VISTRA-DROP",))

    def test_mtls_configuration_requires_and_loads_all_certificate_paths(self) -> None:
        path = Path(__file__).resolve().parents[1] / "config.example.json"
        with tempfile.TemporaryDirectory() as directory:
            certificate_paths = [Path(directory) / name for name in ("cert.pem", "key.pem", "ca.pem")]
            for certificate_path in certificate_paths:
                certificate_path.write_text("test", encoding="utf-8")
            environment = {
                "AWS_IOT_MQTT_AUTH": "mtls",
                "AWS_IOT_CERT_PATH": str(certificate_paths[0]),
                "AWS_IOT_PRIVATE_KEY_PATH": str(certificate_paths[1]),
                "AWS_IOT_ROOT_CA_PATH": str(certificate_paths[2]),
                "VISTRA_METRICS_SOURCE_ID": "new-vps",
            }
            with patch.dict(os.environ, environment, clear=False):
                config = load_config(path)

        self.assertEqual(config.aws.mqtt_auth, "mtls")
        self.assertEqual(config.aws.cert_path, certificate_paths[0])
        self.assertEqual(config.metrics_source_id, "new-vps")

    def test_mtls_configuration_rejects_partial_certificate_paths(self) -> None:
        path = Path(__file__).resolve().parents[1] / "config.example.json"
        with tempfile.TemporaryDirectory() as directory:
            certificate_path = Path(directory) / "cert.pem"
            certificate_path.write_text("test", encoding="utf-8")
            environment = {
                "AWS_IOT_MQTT_AUTH": "mtls",
                "AWS_IOT_CERT_PATH": str(certificate_path),
                "AWS_IOT_PRIVATE_KEY_PATH": "",
                "AWS_IOT_ROOT_CA_PATH": "",
            }
            with patch.dict(os.environ, environment, clear=False):
                with self.assertRaises(ConfigError):
                    load_config(path)

    def test_example_rules_match_ssh_and_nginx_samples(self) -> None:
        path = Path(__file__).resolve().parents[1] / "config.example.json"
        engine = RuleEngine(load_config(path).rules)

        ssh_opened = []
        for second in range(5):
            ssh_opened.extend(
                engine.process(
                    "ssh-journal",
                    "Failed password for invalid user test from 203.0.113.10 port 2222 ssh2",
                    float(second),
                )
            )

        nginx_opened = []
        sample = (
            '198.51.100.5 - - [08/Nov/2026:12:00:00 +0000] '
            '"GET /.env HTTP/1.1" 404 153 "-" "scanner"'
        )
        for second in range(3):
            nginx_opened.extend(
                engine.process("nginx-access", sample, 100.0 + second)
            )

        self.assertTrue(any(item.rule_id == "ssh-failed-login" for item in ssh_opened))
        self.assertTrue(any(item.rule_id == "nginx-sensitive-path" for item in nginx_opened))

        preauth_opened = []
        for second in range(5):
            preauth_opened.extend(
                engine.process(
                    "ssh-journal",
                    "Connection reset by authenticating user ubuntu 192.0.2.10 port 2200 [preauth]",
                    200.0 + second,
                )
            )
        self.assertTrue(any(item.rule_id == "ssh-preauth-reset" for item in preauth_opened))


class MetricsTests(unittest.TestCase):
    def test_cpu_percent_uses_counter_deltas(self) -> None:
        self.assertEqual(calculate_cpu_percent((100, 200), (125, 300)), 75.0)

    def test_memory_and_network_counters_are_normalized(self) -> None:
        memory = parse_meminfo(
            "MemTotal: 1000 kB\n"
            "MemAvailable: 400 kB\n"
            "Cached: 200 kB\n"
            "SReclaimable: 50 kB\n"
            "Shmem: 10 kB\n"
            "Buffers: 20 kB\n"
            "SwapTotal: 500 kB\n"
            "SwapFree: 400 kB\n"
        )
        received, transmitted = parse_network_totals(
            "Inter-| Receive | Transmit\n"
            " face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\n"
            " lo: 100 0 0 0 0 0 0 0 200 0 0 0 0 0 0 0\n"
            "eth0: 300 0 0 0 0 0 0 0 400 0 0 0 0 0 0 0\n"
        )

        self.assertEqual(memory["memory_percent"], 60.0)
        self.assertEqual(memory["memory_cached_bytes"], 240 * 1024)
        self.assertEqual(memory["memory_available_bytes"], 400 * 1024)
        self.assertEqual(memory["memory_buffers_bytes"], 20 * 1024)
        self.assertEqual(memory["swap_percent"], 20.0)
        self.assertEqual((received, transmitted), (300, 400))

    def test_disk_io_counters_exclude_partitions_and_loop_devices(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            sys_block = Path(directory)
            (sys_block / "sda").mkdir()
            (sys_block / "sda1").mkdir()
            (sys_block / "sda1" / "partition").write_text("1", encoding="utf-8")
            counters = parse_diskstats(
                "8 0 sda 10 0 20 0 30 0 40 0 0 0 0\n"
                "8 1 sda1 5 0 10 0 6 0 12 0 0 0 0\n"
                "7 0 loop0 99 0 99 0 99 0 99 0 0 0 0\n",
                sys_class_block=sys_block,
            )

        self.assertEqual(counters["disk_read_operations"], 10)
        self.assertEqual(counters["disk_read_bytes"], 20 * 512)
        self.assertEqual(counters["disk_write_operations"], 30)
        self.assertEqual(counters["disk_write_bytes"], 40 * 512)

    def test_metrics_history_is_bounded_and_builds_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metrics.json"
            for index in range(4):
                history = update_metrics_history(
                    path,
                    vps_metric_sample(
                        f"2026-11-10T00:0{index}:00+00:00",
                        cpu_percent=index,
                    ),
                    limit=3,
                )

            snapshot = metrics_snapshot(
                history,
                source_id="new-vps",
                host={"hostname": "vps.example"},
            )

        self.assertEqual(len(snapshot["samples"]), 3)
        self.assertEqual(snapshot["samples"][0]["cpu_percent"], 1)
        self.assertEqual(snapshot["interval_seconds"], 300)
        self.assertEqual(snapshot["source_id"], "new-vps")
        self.assertEqual(snapshot["schema_version"], 2)
        self.assertEqual(snapshot["host"]["hostname"], "vps.example")

    def test_metrics_snapshot_stays_below_safe_mqtt_payload_size(self) -> None:
        sample = {
            **vps_metric_sample("2026-11-10T00:00:00+00:00", cpu_percent=100),
            "padding": "x" * 800,
        }
        history = [
            {**sample, "timestamp": f"2026-11-10T{i // 60:02d}:{i % 60:02d}:00+00:00"}
            for i in range(288)
        ]

        snapshot = metrics_snapshot(history)
        encoded = json.dumps(snapshot, separators=(",", ":")).encode("utf-8")

        self.assertLessEqual(len(encoded), MAX_PUBLISH_PAYLOAD_BYTES)
        self.assertLess(len(snapshot["samples"]), len(history))

    def test_metrics_can_still_publish_when_history_cannot_be_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "metrics.json"
            sample = vps_metric_sample("2026-11-10T00:00:00+00:00")
            with patch("security_monitor.metrics.os.replace", side_effect=OSError("disk full")):
                history = update_metrics_history(path, sample, limit=288)

        self.assertEqual(history, [sample])


def routeros_output() -> str:
    sections = {
        "VISTRA_IDENTITY": {"name": "MikroTik"},
        "VISTRA_RESOURCE": {
            "architecture-name": "arm",
            "board-name": "CRS326-24G-2S+",
            "cpu-count": 2,
            "cpu-load": 4,
            "free-hdd-space": 2_600_000,
            "free-memory": 440_000_000,
            "total-hdd-space": 16_000_000,
            "total-memory": 512_000_000,
            "uptime": "08:59:09",
            "version": "7.25.1",
        },
        "VISTRA_HEALTH": [{"name": "cpu-temperature", "value": 65}],
        "VISTRA_INTERFACES": [
            {
                "name": "ether1",
                "type": "ether",
                "running": True,
                "disabled": False,
                "rx-byte": 20_000,
                "tx-byte": 10_000,
                "rx-packet": 200,
                "tx-packet": 100,
                "rx-drop": 1,
                "tx-drop": 2,
                "tx-queue-drop": 0,
                "rx-error": 0,
                "tx-error": 0,
            },
            {
                "name": "ether2",
                "type": "ether",
                "running": False,
                "disabled": False,
                "rx-byte": 0,
                "tx-byte": 0,
            },
        ],
        "VISTRA_SERVICES": [
            {"name": "ssh", "port": 22, "proto": "tcp", "disabled": False},
            {"name": "telnet", "port": 23, "proto": "tcp", "disabled": True},
        ],
    }
    lines = [
        f"{name}={json.dumps(value, separators=(',', ':'))}"
        for name, value in sections.items()
    ]
    lines.extend(
        [
            "VISTRA_CONNECTIONS=7",
            "VISTRA_DHCP_LEASES=0",
            "VISTRA_BRIDGE_HOSTS=1",
        ]
    )
    return "\n".join(lines)


class MikrotikMetricsTests(unittest.TestCase):
    def test_duration_and_routeros_json_are_normalized(self) -> None:
        now = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)
        sample, device, interfaces, services = parse_routeros_snapshot(
            routeros_output(),
            source_id="mikrotik-test",
            traffic_interfaces=("ether1",),
            now=now,
        )

        self.assertEqual(parse_routeros_duration("1w2d03:04:05"), 788645)
        self.assertEqual(parse_routeros_duration("1970-01-03 06:02:00"), 194520)
        self.assertEqual(device["identity"], "MikroTik")
        self.assertEqual(sample["cpu_percent"], 4.0)
        self.assertEqual(sample["temperature_celsius"], 65.0)
        self.assertEqual(sample["network_rx_bytes"], 20_000)
        self.assertEqual(sample["connected_devices"], 1)
        self.assertEqual(len(interfaces), 2)
        self.assertTrue(services[1]["disabled"])

    def test_ssh_collection_uses_fixed_command_and_pinned_host_key(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            key = root / "id_ed25519"
            known_hosts = root / "known_hosts"
            key.write_text("private", encoding="utf-8")
            known_hosts.write_text("host key", encoding="utf-8")
            config = MikrotikConfig(
                enabled=True,
                source_id="mikrotik-test",
                host="10.11.200.2",
                username="vistra-monitor",
                private_key_path=key,
                known_hosts_path=known_hosts,
                traffic_interfaces=("ether1",),
            )
            captured = {}

            def runner(command, **kwargs):
                captured["command"] = command
                captured["kwargs"] = kwargs
                return SimpleNamespace(returncode=0, stdout=routeros_output(), stderr="")

            sample, _, _, _ = collect_routeros_snapshot(
                config,
                runner=runner,
                now=datetime(2026, 11, 12, tzinfo=timezone.utc),
            )

        self.assertEqual(captured["command"][-1], ROUTEROS_SNAPSHOT_COMMAND)
        self.assertIn("StrictHostKeyChecking=yes", captured["command"])
        self.assertIn(f"UserKnownHostsFile={known_hosts}", captured["command"])
        self.assertFalse(captured["kwargs"]["shell"])
        self.assertEqual(sample["active_connections"], 7)

    def test_security_log_collection_uses_a_separate_fixed_command(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            key = root / "id_ed25519"
            known_hosts = root / "known_hosts"
            key.write_text("private", encoding="utf-8")
            known_hosts.write_text("host key", encoding="utf-8")
            config = MikrotikConfig(
                enabled=True,
                security_enabled=True,
                source_id="mikrotik-test",
                host="10.11.200.2",
                username="vistra-monitor",
                private_key_path=key,
                known_hosts_path=known_hosts,
            )
            captured = {}

            def runner(command, **kwargs):
                captured["command"] = command
                captured["kwargs"] = kwargs
                return SimpleNamespace(
                    returncode=0,
                    stdout="VISTRA_SECURITY_LOGS=[]",
                    stderr="",
                )

            records = collect_routeros_security_logs(config, runner=runner)

        self.assertEqual(records, [])
        self.assertEqual(captured["command"][-1], ROUTEROS_SECURITY_COMMAND)
        self.assertIn("StrictHostKeyChecking=yes", captured["command"])
        self.assertFalse(captured["kwargs"]["shell"])

    def test_history_and_payload_are_bounded(self) -> None:
        sample, device, interfaces, services = parse_routeros_snapshot(
            routeros_output(),
            source_id="mikrotik-test",
            traffic_interfaces=("ether1",),
            now=datetime(2026, 11, 12, tzinfo=timezone.utc),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.json"
            history = update_mikrotik_history(path, sample, limit=2)
            second = {**sample, "timestamp": "2026-11-12T00:01:00+00:00"}
            history = update_mikrotik_history(path, second, limit=2)
            payload = mikrotik_metrics_snapshot(
                history,
                device=device,
                interfaces=interfaces,
                services=services,
            )

        self.assertEqual(len(payload["samples"]), 2)
        self.assertEqual(payload["source_id"], "mikrotik-test")


class PublisherTests(unittest.TestCase):
    def test_mtls_publisher_uses_a_dedicated_mqtt_client(self) -> None:
        connection = MagicMock()
        connection.connect.return_value.result.return_value = None
        publish_future = MagicMock()
        publish_future.result.return_value = None
        connection.publish.return_value = (publish_future, 1)
        config = AwsConfig(
            region="us-east-1",
            endpoint="example-ats.iot.us-east-1.amazonaws.com",
            client_id="vistra-security-monitor-test",
            command_topic="monitoring/esp8266/command",
            alert_topic="monitoring/security/alert",
            control_topic="monitoring/security/control",
            metrics_topic="monitoring/vps/metrics",
            dry_run=False,
            mqtt_auth="mtls",
            cert_path=Path("/certificate.pem"),
            private_key_path=Path("/private.key"),
            root_ca_path=Path("/root-ca.pem"),
        )

        build_connection = MagicMock(return_value=connection)
        fake_awsiot = ModuleType("awsiot")
        fake_awsiot.mqtt_connection_builder = SimpleNamespace(  # type: ignore[attr-defined]
            mtls_from_path=build_connection
        )
        fake_awscrt = ModuleType("awscrt")
        fake_awscrt.mqtt = SimpleNamespace(  # type: ignore[attr-defined]
            QoS=SimpleNamespace(AT_LEAST_ONCE=1)
        )
        with patch.dict(
            sys.modules,
            {"awsiot": fake_awsiot, "awscrt": fake_awscrt},
        ):
            publisher = AwsIotPublisher(config)
            publisher.publish_metrics({"schema_version": 1})
            publisher.close()

        client_id = build_connection.call_args.kwargs["client_id"]
        self.assertTrue(client_id.startswith("vistra-security-monitor-test-publish-"))
        connection.publish.assert_called_once()
        publish_future.result.assert_called_once_with(timeout=15)
        connection.disconnect.return_value.result.assert_called_once_with(timeout=3)


if __name__ == "__main__":
    unittest.main()
