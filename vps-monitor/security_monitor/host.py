"""Lightweight, read-only Linux host snapshots and state-change events."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .config import HostMonitorConfig
from .events import SecurityEvent, event_uid

try:  # pragma: no cover - pwd is present on the Ubuntu collector.
    import pwd
except ImportError:  # Allows parser/engine tests to run on Windows.
    pwd = None  # type: ignore[assignment]


class HostMonitor:
    def __init__(
        self,
        config: HostMonitorConfig,
        *,
        proc_root: Path = Path("/proc"),
        sys_root: Path = Path("/sys"),
    ) -> None:
        self.config = config
        self.proc_root = proc_root
        self.sys_root = sys_root
        self._last_cpu: tuple[int, int] | None = None
        self._last_process_ticks: dict[int, int] = {}
        self._service_states: dict[str, dict[str, str]] = {}
        self._firewall_hashes: dict[str, str] = {}
        self._last_slow_poll = 0.0
        self._cached_services: list[dict[str, Any]] = []
        self._cached_network: dict[str, Any] = {
            "interfaces": [],
            "listening_ports": [],
            "connections": [],
        }
        self._capabilities: dict[str, Any] = {}
        self._diagnostics: dict[str, Any] = {}

    def _cpu_times(self) -> tuple[int, int]:
        fields = (self.proc_root / "stat").read_text(encoding="utf-8").splitlines()[0].split()
        if not fields or fields[0] != "cpu":
            raise ValueError("aggregate CPU counters are unavailable")
        values = [int(value) for value in fields[1:9]]
        values.extend([0] * (8 - len(values)))
        user, nice, system, idle, iowait, irq, softirq, steal = values[:8]
        idle_total = idle + iowait
        active = user + nice + system + irq + softirq + steal
        return idle_total, idle_total + active

    @staticmethod
    def _cpu_percent(before: tuple[int, int], after: tuple[int, int]) -> float:
        idle_delta = after[0] - before[0]
        total_delta = after[1] - before[1]
        if total_delta <= 0 or idle_delta < 0:
            return 0.0
        return round(max(0.0, min(100.0, (total_delta - idle_delta) * 100 / total_delta)), 2)

    def _memory_total(self) -> int:
        for line in (self.proc_root / "meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) * 1024
        return 0

    def _processes(self, total_delta: int) -> list[dict[str, Any]]:
        current_ticks: dict[int, int] = {}
        records: list[dict[str, Any]] = []
        memory_total = self._memory_total()
        for item in self.proc_root.iterdir():
            if not item.name.isdigit():
                continue
            pid = int(item.name)
            try:
                raw_stat = (item / "stat").read_text(encoding="utf-8")
                closing = raw_stat.rfind(")")
                name = raw_stat[raw_stat.find("(") + 1 : closing][:80]
                fields = raw_stat[closing + 2 :].split()
                ticks = int(fields[11]) + int(fields[12])
                rss_pages = int(fields[21])
                uid = (item / "status").stat().st_uid
            except (OSError, ValueError, IndexError):
                continue
            current_ticks[pid] = ticks
            previous = self._last_process_ticks.get(pid, ticks)
            cpu_percent = (
                max(0.0, (ticks - previous) * 100 / total_delta) if total_delta > 0 else 0.0
            )
            rss_bytes = max(0, rss_pages * (os.sysconf("SC_PAGE_SIZE") or 4096))
            try:
                owner = pwd.getpwuid(uid).pw_name if pwd is not None else str(uid)
            except KeyError:
                owner = str(uid)
            records.append(
                {
                    "pid": pid,
                    "name": name,
                    "owner": owner[:64],
                    "cpu_percent": round(cpu_percent, 2),
                    "memory_percent": (
                        round(rss_bytes * 100 / memory_total, 2) if memory_total else 0.0
                    ),
                }
            )
        self._last_process_ticks = current_ticks
        records.sort(key=lambda row: (row["cpu_percent"], row["memory_percent"]), reverse=True)
        return records[: self.config.process_limit]

    @staticmethod
    def _endpoint(value: str) -> tuple[str, int | None]:
        value = value.strip()
        if value.startswith("[") and "]:" in value:
            host, raw_port = value[1:].rsplit("]:", 1)
        elif ":" in value:
            host, raw_port = value.rsplit(":", 1)
        else:
            return value, None
        try:
            return host, int(raw_port)
        except ValueError:
            return host, None

    def _network_snapshot(self) -> dict[str, Any]:
        interfaces: list[dict[str, Any]] = []
        net_root = self.sys_root / "class" / "net"
        try:
            interface_paths = sorted(net_root.iterdir(), key=lambda path: path.name)
        except OSError:
            interface_paths = []
        for path in interface_paths:
            try:
                state = (path / "operstate").read_text(encoding="utf-8").strip()
                mtu = int((path / "mtu").read_text(encoding="utf-8").strip())
                rx_bytes = int((path / "statistics" / "rx_bytes").read_text().strip())
                tx_bytes = int((path / "statistics" / "tx_bytes").read_text().strip())
            except (OSError, ValueError):
                continue
            interfaces.append(
                {
                    "name": path.name[:32],
                    "state": state[:16],
                    "mtu": mtu,
                    "rx_bytes": rx_bytes,
                    "tx_bytes": tx_bytes,
                }
            )

        connections: list[dict[str, Any]] = []
        listening: set[tuple[str, int]] = set()
        ss_path = shutil.which("ss")
        if ss_path:
            try:
                completed = subprocess.run(
                    [ss_path, "-H", "-tuna"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=5,
                    check=False,
                )
                if completed.returncode == 0:
                    for line in completed.stdout.splitlines()[:500]:
                        fields = line.split()
                        if len(fields) < 6:
                            continue
                        protocol, state = fields[0].lower(), fields[1].upper()
                        local_host, local_port = self._endpoint(fields[-2])
                        remote_host, remote_port = self._endpoint(fields[-1])
                        if state in {"LISTEN", "UNCONN"} and local_port:
                            listening.add((protocol, local_port))
                        if len(connections) < 100:
                            connections.append(
                                {
                                    "protocol": protocol[:8],
                                    "state": state[:16],
                                    "local_address": local_host[:64],
                                    "local_port": local_port,
                                    "remote_address": remote_host[:64],
                                    "remote_port": remote_port,
                                }
                            )
                self._capabilities["network_connections"] = completed.returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                self._capabilities["network_connections"] = False
        else:
            self._capabilities["network_connections"] = False
        return {
            "interfaces": interfaces,
            "listening_ports": [
                {"protocol": protocol, "port": port}
                for protocol, port in sorted(listening, key=lambda item: (item[1], item[0]))
            ],
            "connections": connections,
        }

    def _service_snapshot(self, now: float) -> tuple[list[dict[str, Any]], list[SecurityEvent]]:
        records: list[dict[str, Any]] = []
        events: list[SecurityEvent] = []
        systemctl = shutil.which("systemctl")
        if not systemctl:
            self._capabilities["service_monitoring"] = False
            return records, events
        self._capabilities["service_monitoring"] = True
        for service in self.config.services:
            try:
                completed = subprocess.run(
                    [
                        systemctl,
                        "show",
                        service.unit,
                        "--property=LoadState",
                        "--property=ActiveState",
                        "--property=SubState",
                        "--no-pager",
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=5,
                    check=False,
                )
                values = {}
                for line in completed.stdout.splitlines():
                    if "=" in line:
                        key, value = line.split("=", 1)
                        values[key] = value
                load_state = values.get("LoadState", "not-found")
                active_state = values.get("ActiveState", "unknown")
                sub_state = values.get("SubState", "unknown")
            except (OSError, subprocess.TimeoutExpired):
                load_state, active_state, sub_state = "unknown", "unknown", "unknown"
            record = {
                "unit": service.unit,
                "installed": load_state == "loaded",
                "active_state": active_state,
                "sub_state": sub_state,
                "severity": service.severity,
            }
            records.append(record)
            previous = self._service_states.get(service.unit)
            current = {
                "load_state": load_state,
                "active_state": active_state,
                "sub_state": sub_state,
            }
            if (
                previous
                and previous.get("load_state") == "loaded"
                and previous.get("active_state") == "active"
                and load_state == "loaded"
                and active_state != "active"
            ):
                events.append(
                    SecurityEvent(
                        event_uid=event_uid("service", service.unit, now, active_state, sub_state),
                        event_type="service_inactive",
                        source="systemd",
                        severity=service.severity,
                        classification="anomaly",
                        description=f"Installed service {service.unit} became {active_state} ({sub_state}).",
                        observed_at=now,
                        target_service=service.unit,
                        metadata={"previous": previous, "current": current},
                    )
                )
            self._service_states[service.unit] = current
        return records, events

    def _firewall_events(self, now: float) -> list[SecurityEvent]:
        events: list[SecurityEvent] = []
        readable = 0
        unavailable: list[str] = []
        for path in self.config.firewall_files:
            try:
                content = path.read_bytes()
            except (FileNotFoundError, PermissionError, OSError):
                unavailable.append(str(path))
                continue
            readable += 1
            digest = hashlib.sha256(content).hexdigest()
            previous = self._firewall_hashes.get(str(path))
            if previous and previous != digest:
                events.append(
                    SecurityEvent(
                        event_uid=event_uid("firewall", path, now, digest),
                        event_type="firewall_config_changed",
                        source="ufw-config",
                        severity="high",
                        classification="anomaly",
                        description=f"A monitored UFW configuration file changed: {path.name}.",
                        observed_at=now,
                        target_service="ufw",
                        metadata={
                            "path": str(path),
                            "previous_sha256": previous,
                            "current_sha256": digest,
                        },
                    )
                )
            self._firewall_hashes[str(path)] = digest
        self._capabilities["firewall_config_monitoring"] = readable > 0
        if unavailable:
            self._diagnostics["unreadable_firewall_files"] = unavailable
        else:
            self._diagnostics.pop("unreadable_firewall_files", None)
        return events

    def poll(self, now: float) -> tuple[list[SecurityEvent], dict[str, Any]]:
        events: list[SecurityEvent] = []
        try:
            current_cpu = self._cpu_times()
            before = self._last_cpu
            self._last_cpu = current_cpu
            total_delta = current_cpu[1] - before[1] if before else 0
            cpu_percent = self._cpu_percent(before, current_cpu) if before else 0.0
            processes = self._processes(total_delta)
            self._capabilities["process_monitoring"] = True
            self._capabilities["cpu_monitoring"] = before is not None
            if before is not None:
                events.append(
                    SecurityEvent(
                        event_uid=event_uid("cpu", f"{now:.6f}"),
                        event_type="host_cpu_sample",
                        source="procfs",
                        severity="info",
                        classification="observed",
                        description=f"Host CPU utilization sampled at {cpu_percent:.1f}%.",
                        observed_at=now,
                        metadata={"value": cpu_percent, "top_processes": processes[:5]},
                        persist=False,
                    )
                )
        except (OSError, ValueError, IndexError) as exc:
            cpu_percent = None
            processes = []
            self._capabilities["cpu_monitoring"] = False
            self._capabilities["process_monitoring"] = False
            self._diagnostics["procfs"] = type(exc).__name__

        if now - self._last_slow_poll >= 30 or not self._cached_services:
            services, service_events = self._service_snapshot(now)
            self._cached_services = services
            events.extend(service_events)
            events.extend(self._firewall_events(now))
            self._cached_network = self._network_snapshot()
            self._last_slow_poll = now

        snapshot = {
            "cpu_percent": cpu_percent,
            "top_processes": processes,
            "services": self._cached_services,
            "network": self._cached_network,
        }
        return events, snapshot

    @property
    def capabilities(self) -> dict[str, Any]:
        return dict(self._capabilities)

    @property
    def diagnostics(self) -> dict[str, Any]:
        return dict(self._diagnostics)

    def export_state(self) -> dict[str, Any]:
        return {
            "service_states": self._service_states,
            "firewall_hashes": self._firewall_hashes,
        }

    def restore(self, value: object) -> None:
        if not isinstance(value, dict):
            return
        services = value.get("service_states")
        firewalls = value.get("firewall_hashes")
        if isinstance(services, dict):
            self._service_states = {
                str(key): dict(item)
                for key, item in services.items()
                if isinstance(item, dict)
            }
        if isinstance(firewalls, dict):
            self._firewall_hashes = {
                str(key): str(item)
                for key, item in firewalls.items()
                if isinstance(item, str)
            }
