"""Read-only MikroTik RouterOS collection through a pinned SSH identity."""

from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .config import MikrotikConfig


MIKROTIK_SCHEMA_VERSION = 1
MIKROTIK_INTERVAL_SECONDS = 60
MAX_PAYLOAD_BYTES = 120_000
MAX_SSH_OUTPUT_BYTES = 512_000
REQUIRED_SAMPLE_FIELDS = {
    "timestamp",
    "cpu_percent",
    "memory_percent",
    "memory_used_bytes",
    "memory_total_bytes",
    "storage_percent",
    "storage_used_bytes",
    "storage_total_bytes",
    "temperature_celsius",
    "uptime_seconds",
    "network_rx_bytes",
    "network_tx_bytes",
    "active_connections",
    "connected_devices",
    "running_interfaces",
    "interface_count",
    "interface_errors",
    "interface_drops",
}
MARKERS = {
    "identity": "VISTRA_IDENTITY=",
    "resource": "VISTRA_RESOURCE=",
    "health": "VISTRA_HEALTH=",
    "interfaces": "VISTRA_INTERFACES=",
    "services": "VISTRA_SERVICES=",
    "connections": "VISTRA_CONNECTIONS=",
    "dhcp_leases": "VISTRA_DHCP_LEASES=",
    "bridge_hosts": "VISTRA_BRIDGE_HOSTS=",
}
ROUTEROS_SNAPSHOT_COMMAND = "; ".join(
    (
        ':put ("VISTRA_IDENTITY=" . [:serialize to=json value=[/system identity print as-value]])',
        ':put ("VISTRA_RESOURCE=" . [:serialize to=json value=[/system resource print as-value]])',
        ':put ("VISTRA_HEALTH=" . [:serialize to=json value=[/system health print as-value]])',
        ':put ("VISTRA_INTERFACES=" . [:serialize to=json value=[/interface print stats as-value]])',
        ':put ("VISTRA_SERVICES=" . [:serialize to=json value=[/ip service print as-value]])',
        ':put ("VISTRA_CONNECTIONS=" . [/ip firewall connection print count-only])',
        ':put ("VISTRA_DHCP_LEASES=" . [/ip dhcp-server lease print count-only])',
        ':put ("VISTRA_BRIDGE_HOSTS=" . [/interface bridge host print count-only])',
    )
)


class MikrotikCollectionError(RuntimeError):
    pass


def parse_routeros_duration(value: object) -> int:
    if not isinstance(value, str) or not value.strip():
        raise MikrotikCollectionError("RouterOS uptime is unavailable")
    text = value.strip()
    # RouterOS' JSON serializer emits durations longer than 24 hours as an
    # epoch-relative date/time (for example, two days becomes 1970-01-03).
    try:
        serialized_time = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        serialized_time = None
    if serialized_time is not None:
        seconds = int((serialized_time - datetime(1970, 1, 1)).total_seconds())
        if seconds >= 0:
            return seconds
    colon_match = re.fullmatch(
        r"(?:(?P<weeks>\d+)w)?(?:(?P<days>\d+)d)?(?P<hours>\d{1,2}):(?P<minutes>\d{2}):(?P<seconds>\d{2})",
        text,
    )
    if colon_match:
        groups = {name: int(raw or 0) for name, raw in colon_match.groupdict().items()}
        return (
            groups["weeks"] * 604800
            + groups["days"] * 86400
            + groups["hours"] * 3600
            + groups["minutes"] * 60
            + groups["seconds"]
        )
    tokens = re.findall(r"(\d+)(w|d|h|m|s)", text)
    if not tokens or "".join(f"{amount}{unit}" for amount, unit in tokens) != text:
        raise MikrotikCollectionError("RouterOS uptime format is unsupported")
    multipliers = {"w": 604800, "d": 86400, "h": 3600, "m": 60, "s": 1}
    return sum(int(amount) * multipliers[unit] for amount, unit in tokens)


def _number(value: object, name: str, *, maximum: float | None = None) -> float:
    if isinstance(value, bool):
        raise MikrotikCollectionError(f"{name} must be numeric")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise MikrotikCollectionError(f"{name} must be numeric") from exc
    if number < 0 or (maximum is not None and number > maximum):
        raise MikrotikCollectionError(f"{name} is outside the supported range")
    return number


def _integer(value: object, name: str, *, maximum: int = 2**63 - 1) -> int:
    number = _number(value, name, maximum=float(maximum))
    if not number.is_integer():
        raise MikrotikCollectionError(f"{name} must be an integer")
    return int(number)


def _boolean(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.lower() in {"true", "yes"}:
        return True
    if isinstance(value, str) and value.lower() in {"false", "no"}:
        return False
    return False


def _text(value: object, name: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise MikrotikCollectionError(f"{name} must be text")
    value = value.strip()
    if not value or len(value) > maximum or any(ord(character) < 32 for character in value):
        raise MikrotikCollectionError(f"{name} is invalid")
    return value


def _record(value: object, name: str) -> dict[str, Any]:
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict):
        return value[0]
    if not isinstance(value, dict):
        raise MikrotikCollectionError(f"{name} must contain one RouterOS record")
    return value


def _records(value: object, name: str, maximum: int) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list) or len(value) > maximum:
        raise MikrotikCollectionError(f"{name} must be a bounded RouterOS record list")
    if not all(isinstance(item, dict) for item in value):
        raise MikrotikCollectionError(f"{name} contains an invalid RouterOS record")
    return value


def _marker_values(raw: str) -> dict[str, object]:
    if len(raw.encode("utf-8")) > MAX_SSH_OUTPUT_BYTES:
        raise MikrotikCollectionError("RouterOS SSH output exceeds the safety limit")
    values: dict[str, object] = {}
    for line in raw.splitlines():
        line = line.strip()
        for name, marker in MARKERS.items():
            if not line.startswith(marker):
                continue
            encoded = line[len(marker) :].strip()
            try:
                values[name] = json.loads(encoded) if name not in {
                    "connections",
                    "dhcp_leases",
                    "bridge_hosts",
                } else int(encoded)
            except (json.JSONDecodeError, TypeError, ValueError) as exc:
                raise MikrotikCollectionError(f"RouterOS {name} output is invalid") from exc
            break
    missing = set(MARKERS) - values.keys()
    if missing:
        raise MikrotikCollectionError(
            f"RouterOS output is missing required sections: {', '.join(sorted(missing))}"
        )
    return values


def parse_routeros_snapshot(
    raw: str,
    *,
    source_id: str,
    traffic_interfaces: tuple[str, ...],
    now: datetime | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    values = _marker_values(raw)
    identity = _record(values["identity"], "identity")
    resource = _record(values["resource"], "resource")
    raw_health = _records(values["health"], "health", 32)
    raw_interfaces = _records(values["interfaces"], "interfaces", 128)
    raw_services = _records(values["services"], "services", 64)

    total_memory = _integer(resource.get("total-memory"), "total-memory")
    free_memory = _integer(resource.get("free-memory"), "free-memory")
    total_storage = _integer(resource.get("total-hdd-space"), "total-hdd-space")
    free_storage = _integer(resource.get("free-hdd-space"), "free-hdd-space")
    if not total_memory or free_memory > total_memory or not total_storage or free_storage > total_storage:
        raise MikrotikCollectionError("RouterOS capacity counters are inconsistent")

    temperatures = [
        _number(item.get("value"), "health temperature", maximum=250)
        for item in raw_health
        if str(item.get("name", "")).lower() in {
            "temperature",
            "cpu-temperature",
            "board-temperature1",
        }
    ]
    interfaces: list[dict[str, Any]] = []
    for item in raw_interfaces:
        name = _text(item.get("name"), "interface name", 64)
        if name == "lo":
            continue
        interfaces.append(
            {
                "name": name,
                "type": str(item.get("type") or "unknown")[:32],
                "running": _boolean(item.get("running")),
                "disabled": _boolean(item.get("disabled")),
                "slave": _boolean(item.get("slave")),
                "rx_bytes": _integer(item.get("rx-byte", 0), "interface rx-byte"),
                "tx_bytes": _integer(item.get("tx-byte", 0), "interface tx-byte"),
                "rx_packets": _integer(item.get("rx-packet", 0), "interface rx-packet"),
                "tx_packets": _integer(item.get("tx-packet", 0), "interface tx-packet"),
                "rx_drops": _integer(item.get("rx-drop", 0), "interface rx-drop"),
                "tx_drops": _integer(item.get("tx-drop", 0), "interface tx-drop"),
                "tx_queue_drops": _integer(
                    item.get("tx-queue-drop", 0), "interface tx-queue-drop"
                ),
                "rx_errors": _integer(item.get("rx-error", 0), "interface rx-error"),
                "tx_errors": _integer(item.get("tx-error", 0), "interface tx-error"),
            }
        )

    by_name = {item["name"]: item for item in interfaces}
    selected = [by_name[name] for name in traffic_interfaces if name in by_name]
    missing_interfaces = [name for name in traffic_interfaces if name not in by_name]
    services = [
        {
            "name": _text(item.get("name"), "service name", 64),
            "port": _integer(item.get("port", 0), "service port", maximum=65535),
            "protocol": str(item.get("proto") or "tcp")[:8],
            "disabled": _boolean(item.get("disabled")),
        }
        for item in raw_services
        if not _boolean(item.get("dynamic")) and item.get("name")
    ]
    observed_at = now or datetime.now(timezone.utc)
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    used_memory = total_memory - free_memory
    used_storage = total_storage - free_storage
    sample = {
        "timestamp": observed_at.astimezone(timezone.utc).isoformat(),
        "cpu_percent": _number(resource.get("cpu-load"), "cpu-load", maximum=100),
        "memory_percent": round(used_memory * 100 / total_memory, 3),
        "memory_used_bytes": used_memory,
        "memory_total_bytes": total_memory,
        "storage_percent": round(used_storage * 100 / total_storage, 3),
        "storage_used_bytes": used_storage,
        "storage_total_bytes": total_storage,
        "temperature_celsius": max(temperatures) if temperatures else None,
        "uptime_seconds": parse_routeros_duration(resource.get("uptime")),
        "network_rx_bytes": sum(item["rx_bytes"] for item in selected),
        "network_tx_bytes": sum(item["tx_bytes"] for item in selected),
        "active_connections": _integer(values["connections"], "active connections", maximum=10_000_000),
        "connected_devices": max(
            _integer(values["dhcp_leases"], "DHCP leases", maximum=1_000_000),
            _integer(values["bridge_hosts"], "bridge hosts", maximum=1_000_000),
        ),
        "running_interfaces": sum(
            1 for item in interfaces if item["running"] and not item["disabled"]
        ),
        "interface_count": len(interfaces),
        "interface_errors": sum(
            item["rx_errors"] + item["tx_errors"] for item in interfaces
        ),
        "interface_drops": sum(
            item["rx_drops"] + item["tx_drops"] + item["tx_queue_drops"]
            for item in interfaces
        ),
    }
    device = {
        "identity": _text(identity.get("name"), "system identity", 128),
        "model": _text(resource.get("board-name"), "board name", 128),
        "routeros_version": _text(resource.get("version"), "RouterOS version", 64),
        "architecture": _text(resource.get("architecture-name"), "architecture", 32),
        "cpu_count": _integer(resource.get("cpu-count", 1), "cpu-count", maximum=1024),
        "source_id": source_id,
        "missing_traffic_interfaces": missing_interfaces,
    }
    return sample, device, interfaces, services


def collect_routeros_snapshot(
    config: MikrotikConfig,
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    now: datetime | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    if not config.enabled:
        raise MikrotikCollectionError("MikroTik collection is not enabled")
    target = f"{config.username}@{config.host}"
    command = [
        "ssh",
        "-i",
        str(config.private_key_path),
        "-p",
        str(config.port),
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        f"UserKnownHostsFile={config.known_hosts_path}",
        "-o",
        f"ConnectTimeout={config.connect_timeout_seconds}",
        "-o",
        "LogLevel=ERROR",
        target,
        ROUTEROS_SNAPSHOT_COMMAND,
    ]
    try:
        completed = runner(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="strict",
            timeout=config.connect_timeout_seconds + 20,
            check=False,
            shell=False,
        )
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise MikrotikCollectionError("could not execute the pinned RouterOS SSH collector") from exc
    if completed.returncode != 0:
        raise MikrotikCollectionError(
            f"RouterOS SSH collector exited with status {completed.returncode}"
        )
    return parse_routeros_snapshot(
        completed.stdout,
        source_id=config.source_id,
        traffic_interfaces=config.traffic_interfaces,
        now=now,
    )


def update_mikrotik_history(
    path: Path,
    sample: dict[str, Any],
    *,
    limit: int,
) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = []
    try:
        if path.stat().st_size > 1_000_000:
            raise ValueError("history is unexpectedly large")
        stored = json.loads(path.read_text(encoding="utf-8"))
        records = stored.get("samples") if isinstance(stored, dict) else None
        if stored.get("schema_version") == MIKROTIK_SCHEMA_VERSION and isinstance(records, list):
            history = [
                item
                for item in records
                if isinstance(item, dict) and REQUIRED_SAMPLE_FIELDS <= item.keys()
            ]
    except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError, AttributeError):
        history = []
    history = [item for item in history if item.get("timestamp") != sample.get("timestamp")]
    history.append(dict(sample))
    try:
        history.sort(
            key=lambda item: datetime.fromisoformat(
                str(item["timestamp"]).replace("Z", "+00:00")
            )
        )
    except (KeyError, TypeError, ValueError):
        history = [dict(sample)]
    history = history[-limit:]
    payload = {"schema_version": MIKROTIK_SCHEMA_VERSION, "samples": history}
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(
            json.dumps(payload, separators=(",", ":"), ensure_ascii=True),
            encoding="utf-8",
        )
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except OSError as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise MikrotikCollectionError("could not persist MikroTik recovery history") from exc
    return history


def mikrotik_metrics_snapshot(
    history: list[dict[str, Any]],
    *,
    device: dict[str, Any],
    interfaces: list[dict[str, Any]],
    services: list[dict[str, Any]],
) -> dict[str, Any]:
    if not history:
        raise MikrotikCollectionError("MikroTik history must contain a sample")
    samples = list(history)
    while samples:
        payload = {
            "schema_version": MIKROTIK_SCHEMA_VERSION,
            "source_id": device["source_id"],
            "generated_at": samples[-1]["timestamp"],
            "interval_seconds": MIKROTIK_INTERVAL_SECONDS,
            "device": device,
            "interfaces": interfaces,
            "services": services,
            "samples": samples,
        }
        if len(json.dumps(payload, separators=(",", ":")).encode("utf-8")) <= MAX_PAYLOAD_BYTES:
            return payload
        samples.pop(0)
    raise MikrotikCollectionError("one MikroTik sample exceeds the MQTT payload limit")
