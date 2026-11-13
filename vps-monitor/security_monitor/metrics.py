"""Collect bounded, read-only Linux VPS metrics and persist a short retry history."""

from __future__ import annotations

import json
import logging
import os
import platform
import re
import shutil
import socket
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


METRICS_SCHEMA_VERSION = 2
METRICS_INTERVAL_SECONDS = 300
MAX_PUBLISH_PAYLOAD_BYTES = 120_000
LEGACY_METRIC_SAMPLE_FIELDS = {
    "timestamp",
    "cpu_percent",
    "cpu_count",
    "memory_percent",
    "memory_total_bytes",
    "memory_used_bytes",
    "memory_cached_bytes",
    "disk_percent",
    "disk_used_bytes",
    "disk_total_bytes",
    "load_1",
    "load_5",
    "load_15",
    "network_rx_bytes",
    "network_tx_bytes",
    "uptime_seconds",
    "process_count",
}
PSEUDO_FILESYSTEMS = {
    "autofs",
    "bpf",
    "cgroup",
    "cgroup2",
    "configfs",
    "debugfs",
    "devpts",
    "devtmpfs",
    "fusectl",
    "hugetlbfs",
    "mqueue",
    "nsfs",
    "proc",
    "pstore",
    "securityfs",
    "squashfs",
    "sysfs",
    "tmpfs",
    "tracefs",
    "ramfs",
}
logger = logging.getLogger(__name__)


class MetricsCollectionError(RuntimeError):
    pass


def _cpu_time_rows(path: Path) -> dict[str, tuple[int, int]]:
    rows: dict[str, tuple[int, int]] = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            fields = line.split()
            if not fields or not re.fullmatch(r"cpu(?:\d+)?", fields[0]):
                continue
            if len(fields) < 5:
                raise ValueError("CPU row is incomplete")
            values = [int(value) for value in fields[1:9]]
            values.extend([0] * (8 - len(values)))
            user, nice, system, idle, iowait, irq, softirq, steal = values[:8]
            idle_total = idle + iowait
            active_total = user + nice + system + irq + softirq + steal
            rows[fields[0]] = (idle_total, idle_total + active_total)
    except (OSError, ValueError) as exc:
        raise MetricsCollectionError("could not read CPU counters") from exc
    if "cpu" not in rows:
        raise MetricsCollectionError("aggregate CPU row is missing")
    return rows


def _cpu_times(path: Path) -> tuple[int, int]:
    return _cpu_time_rows(path)["cpu"]


def calculate_cpu_percent(before: tuple[int, int], after: tuple[int, int]) -> float:
    idle_delta = after[0] - before[0]
    total_delta = after[1] - before[1]
    if total_delta <= 0 or idle_delta < 0:
        return 0.0
    active_delta = max(0, total_delta - idle_delta)
    return round(min(100.0, max(0.0, active_delta * 100 / total_delta)), 2)


def parse_meminfo(raw: str) -> dict[str, int | float]:
    values: dict[str, int] = {}
    try:
        for line in raw.splitlines():
            name, raw_value = line.split(":", 1)
            fields = raw_value.strip().split()
            if not fields:
                continue
            multiplier = 1024 if len(fields) > 1 and fields[1].lower() == "kb" else 1
            values[name] = int(fields[0]) * multiplier
    except (TypeError, ValueError) as exc:
        raise MetricsCollectionError("could not parse memory counters") from exc

    total = values.get("MemTotal", 0)
    available = values.get("MemAvailable")
    buffers = max(0, values.get("Buffers", 0))
    if available is None:
        available = values.get("MemFree", 0) + buffers + values.get("Cached", 0)
    if total <= 0 or available < 0:
        raise MetricsCollectionError("memory totals are unavailable")

    available = min(available, total)
    cached = max(
        0,
        values.get("Cached", 0)
        + values.get("SReclaimable", 0)
        - values.get("Shmem", 0),
    )
    used = max(0, total - available)
    swap_total = max(0, values.get("SwapTotal", 0))
    swap_free = min(max(0, values.get("SwapFree", 0)), swap_total)
    swap_used = max(0, swap_total - swap_free)
    return {
        "memory_total_bytes": total,
        "memory_used_bytes": used,
        "memory_available_bytes": available,
        "memory_cached_bytes": min(cached, total),
        "memory_buffers_bytes": min(buffers, total),
        "memory_percent": round(used * 100 / total, 2),
        "swap_total_bytes": swap_total,
        "swap_used_bytes": swap_used,
        "swap_percent": round(swap_used * 100 / swap_total, 2) if swap_total else 0.0,
    }


def _network_rows(raw: str) -> dict[str, tuple[int, int]]:
    counters: dict[str, tuple[int, int]] = {}
    try:
        for line in raw.splitlines()[2:]:
            if ":" not in line:
                continue
            interface, raw_counters = line.split(":", 1)
            fields = raw_counters.split()
            if len(fields) < 9:
                raise ValueError("network row is incomplete")
            counters[interface.strip()] = (int(fields[0]), int(fields[8]))
    except (TypeError, ValueError) as exc:
        raise MetricsCollectionError("could not parse network counters") from exc
    return counters


def parse_network_totals(raw: str) -> tuple[int, int]:
    received = 0
    transmitted = 0
    for interface, counters in _network_rows(raw).items():
        if interface == "lo":
            continue
        received += counters[0]
        transmitted += counters[1]
    return received, transmitted


def collect_network_interfaces(
    raw: str,
    *,
    sys_class_net: Path = Path("/sys/class/net"),
) -> list[dict[str, Any]]:
    interfaces: list[dict[str, Any]] = []
    for name, (received, transmitted) in sorted(_network_rows(raw).items()):
        if name == "lo" or len(interfaces) >= 64:
            continue
        base = sys_class_net / name

        def read_text(filename: str, maximum: int = 64) -> str | None:
            try:
                value = (base / filename).read_text(encoding="utf-8").strip()
            except OSError:
                return None
            return value[:maximum] if value else None

        raw_mtu = read_text("mtu", 12)
        try:
            mtu = int(raw_mtu) if raw_mtu is not None else None
        except ValueError:
            mtu = None
        state = read_text("operstate", 16)
        interfaces.append(
            {
                "name": name[:64],
                "status": state if state in {"up", "down", "unknown", "dormant", "lowerlayerdown", "notpresent", "testing"} else "unknown",
                "mac_address": read_text("address", 32),
                "mtu": mtu,
                "rx_bytes": received,
                "tx_bytes": transmitted,
            }
        )
    return interfaces


def parse_diskstats(
    raw: str,
    *,
    sys_class_block: Path = Path("/sys/class/block"),
) -> dict[str, int]:
    totals = {
        "disk_read_bytes": 0,
        "disk_write_bytes": 0,
        "disk_read_operations": 0,
        "disk_write_operations": 0,
    }
    try:
        for line in raw.splitlines():
            fields = line.split()
            if len(fields) < 14:
                continue
            name = fields[2]
            if name.startswith(("loop", "ram", "fd", "sr", "zram", "dm-")):
                continue
            block_path = sys_class_block / name
            if sys_class_block.exists() and (
                not block_path.exists() or (block_path / "partition").exists()
            ):
                continue
            totals["disk_read_operations"] += int(fields[3])
            totals["disk_read_bytes"] += int(fields[5]) * 512
            totals["disk_write_operations"] += int(fields[7])
            totals["disk_write_bytes"] += int(fields[9]) * 512
    except (TypeError, ValueError) as exc:
        raise MetricsCollectionError("could not parse disk I/O counters") from exc
    return totals


def _decode_mount_path(value: str) -> str:
    return (
        value.replace("\\040", " ")
        .replace("\\011", "\t")
        .replace("\\012", "\n")
        .replace("\\134", "\\")
    )


def collect_filesystems(raw_mounts: str) -> list[dict[str, Any]]:
    filesystems: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in raw_mounts.splitlines():
        fields = line.split()
        if len(fields) < 4:
            continue
        mountpoint = _decode_mount_path(fields[1])
        filesystem_type = fields[2]
        if (
            filesystem_type in PSEUDO_FILESYSTEMS
            or not mountpoint.startswith("/")
            or mountpoint in seen
            or len(filesystems) >= 64
        ):
            continue
        try:
            usage = shutil.disk_usage(mountpoint)
        except OSError:
            continue
        if usage.total <= 0:
            continue
        seen.add(mountpoint)
        filesystems.append(
            {
                "mountpoint": mountpoint[:256],
                "filesystem_type": filesystem_type[:32],
                "total_bytes": int(usage.total),
                "used_bytes": int(usage.used),
                "available_bytes": int(usage.free),
                "percent": round(usage.used * 100 / usage.total, 2) if usage.total else 0.0,
                "read_only": "ro" in fields[3].split(","),
            }
        )
    filesystems.sort(key=lambda item: (item["mountpoint"] != "/", item["mountpoint"]))
    return filesystems


def _primary_ip_address() -> str | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # UDP connect selects the local route without sending application data.
        sock.connect(("192.0.2.1", 9))
        address = str(sock.getsockname()[0])
        return None if address.startswith("127.") else address
    except OSError:
        return None
    finally:
        sock.close()


def collect_host_metadata(
    *,
    os_release_path: Path = Path("/etc/os-release"),
) -> dict[str, Any]:
    release: dict[str, str] = {}
    try:
        for line in os_release_path.read_text(encoding="utf-8").splitlines():
            if "=" not in line or line.startswith("#"):
                continue
            key, value = line.split("=", 1)
            release[key] = value.strip().strip('"').strip("'")
    except OSError:
        pass
    uname = platform.uname()
    return {
        "hostname": socket.gethostname()[:253],
        "ip_address": _primary_ip_address(),
        "os_name": (release.get("NAME") or platform.system() or "Linux")[:128],
        "os_version": (release.get("VERSION") or release.get("VERSION_ID") or "")[:128] or None,
        "kernel_version": (uname.release or "")[:128] or None,
        "architecture": (uname.machine or "")[:32] or None,
    }


def collect_vps_observation(
    *,
    proc_root: Path = Path("/proc"),
    sys_root: Path = Path("/sys"),
    disk_path: Path = Path("/"),
    sleep: Callable[[float], None] = time.sleep,
    now: datetime | None = None,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    before_rows = _cpu_time_rows(proc_root / "stat")
    sleep(0.2)
    after_rows = _cpu_time_rows(proc_root / "stat")

    try:
        memory = parse_meminfo((proc_root / "meminfo").read_text(encoding="utf-8"))
        network_raw = (proc_root / "net" / "dev").read_text(encoding="utf-8")
        received, transmitted = parse_network_totals(network_raw)
        uptime_seconds = int(float((proc_root / "uptime").read_text(encoding="utf-8").split()[0]))
        disk = shutil.disk_usage(disk_path)
        load_1, load_5, load_15 = os.getloadavg()
        process_count = sum(1 for item in proc_root.iterdir() if item.name.isdigit())
    except (OSError, ValueError, IndexError) as exc:
        raise MetricsCollectionError("could not collect Linux VPS metrics") from exc

    try:
        disk_io = parse_diskstats(
            (proc_root / "diskstats").read_text(encoding="utf-8"),
            sys_class_block=sys_root / "class" / "block",
        )
    except (OSError, MetricsCollectionError):
        disk_io = {
            "disk_read_bytes": 0,
            "disk_write_bytes": 0,
            "disk_read_operations": 0,
            "disk_write_operations": 0,
        }
    try:
        mounts = (proc_root / "self" / "mounts").read_text(encoding="utf-8")
        filesystems = collect_filesystems(mounts)
    except OSError:
        filesystems = []
    interfaces = collect_network_interfaces(
        network_raw,
        sys_class_net=sys_root / "class" / "net",
    )

    core_names = sorted(
        (name for name in after_rows if name != "cpu" and name in before_rows),
        key=lambda name: int(name[3:]),
    )
    per_core = [calculate_cpu_percent(before_rows[name], after_rows[name]) for name in core_names]
    observed_at = now or datetime.now(timezone.utc)
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    disk_percent = round(disk.used * 100 / disk.total, 2) if disk.total else 0.0

    sample = {
        "timestamp": observed_at.astimezone(timezone.utc).isoformat(),
        "cpu_percent": calculate_cpu_percent(before_rows["cpu"], after_rows["cpu"]),
        "cpu_count": max(1, len(per_core) or os.cpu_count() or 1),
        "cpu_per_core_percent": per_core,
        **memory,
        "disk_percent": disk_percent,
        "disk_used_bytes": int(disk.used),
        "disk_available_bytes": int(disk.free),
        "disk_total_bytes": int(disk.total),
        **disk_io,
        "load_1": round(float(load_1), 3),
        "load_5": round(float(load_5), 3),
        "load_15": round(float(load_15), 3),
        "network_rx_bytes": received,
        "network_tx_bytes": transmitted,
        "uptime_seconds": max(0, uptime_seconds),
        "process_count": process_count,
    }
    return sample, collect_host_metadata(), filesystems, interfaces


def collect_vps_metrics(
    *,
    proc_root: Path = Path("/proc"),
    disk_path: Path = Path("/"),
    sleep: Callable[[float], None] = time.sleep,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compatibility wrapper returning only the historical sample."""
    sample, _, _, _ = collect_vps_observation(
        proc_root=proc_root,
        disk_path=disk_path,
        sleep=sleep,
        now=now,
    )
    return sample


def update_metrics_history(
    path: Path,
    sample: dict[str, Any],
    *,
    limit: int,
) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = []
    try:
        if path.stat().st_size > 1_000_000:
            raise ValueError("metrics history is unexpectedly large")
        stored = json.loads(path.read_text(encoding="utf-8"))
        records = stored.get("samples") if isinstance(stored, dict) else None
        if (
            isinstance(stored, dict)
            and stored.get("schema_version") in {1, METRICS_SCHEMA_VERSION}
            and isinstance(records, list)
        ):
            history = [
                record
                for record in records
                if isinstance(record, dict) and LEGACY_METRIC_SAMPLE_FIELDS <= record.keys()
            ]
    except FileNotFoundError:
        pass
    except (OSError, ValueError, json.JSONDecodeError):
        history = []

    timestamp = sample.get("timestamp")
    history = [record for record in history if record.get("timestamp") != timestamp]
    history.append(dict(sample))
    try:
        history.sort(
            key=lambda record: datetime.fromisoformat(
                str(record["timestamp"]).replace("Z", "+00:00")
            )
        )
    except (KeyError, TypeError, ValueError):
        history = [dict(sample)]
    history = history[-limit:]

    payload = {"schema_version": METRICS_SCHEMA_VERSION, "samples": history}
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
        logger.warning(
            "Could not persist VPS metrics history; publishing the in-memory snapshot: %s",
            exc,
        )
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
    return history


def metrics_snapshot(
    history: list[dict[str, Any]],
    *,
    source_id: str | None = None,
    host: dict[str, Any] | None = None,
    filesystems: list[dict[str, Any]] | None = None,
    network_interfaces: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not history:
        raise MetricsCollectionError("metrics history must contain at least one sample")
    samples = list(history)
    while samples:
        snapshot: dict[str, Any] = {
            "schema_version": METRICS_SCHEMA_VERSION,
            "generated_at": samples[-1]["timestamp"],
            "interval_seconds": METRICS_INTERVAL_SECONDS,
            "samples": samples,
            "host": host or {},
            "filesystems": filesystems or [],
            "network_interfaces": network_interfaces or [],
        }
        if source_id:
            snapshot["source_id"] = source_id
        encoded_size = len(
            json.dumps(snapshot, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        )
        if encoded_size <= MAX_PUBLISH_PAYLOAD_BYTES:
            return snapshot
        samples.pop(0)
    raise MetricsCollectionError("one VPS metrics sample exceeds the safe MQTT payload size")
