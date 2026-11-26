"""Strict JSON configuration loading for the security monitor."""

from __future__ import annotations

import ipaddress
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import urlparse


IDENTIFIER_PATTERN = re.compile(r"[A-Za-z0-9._:-]+")
SEVERITIES = {"info", "low", "medium", "high", "critical"}


class ConfigError(ValueError):
    """Raised when monitor configuration is unsafe or incomplete."""


@dataclass(frozen=True, slots=True)
class AwsConfig:
    region: str
    endpoint: str
    client_id: str
    command_topic: str
    alert_topic: str
    control_topic: str
    metrics_topic: str
    dry_run: bool
    mikrotik_metrics_topic: str = "monitoring/mikrotik/metrics"
    mqtt_auth: str = "iam"
    cert_path: Path | None = None
    private_key_path: Path | None = None
    root_ca_path: Path | None = None


@dataclass(frozen=True, slots=True)
class SourceConfig:
    source_id: str
    source_type: str
    units: tuple[str, ...] = ()
    matches: tuple[str, ...] = ()
    path: str | None = None
    start_at_end: bool = True


@dataclass(frozen=True, slots=True)
class RuleConfig:
    rule_id: str
    sources: tuple[str, ...]
    pattern: str
    ignore_case: bool
    group_by: str | None
    area: str
    event_type: str
    severity: str
    threshold: int
    window_seconds: float
    cooldown_seconds: float
    message: str
    classification: str = "observed"


@dataclass(frozen=True, slots=True)
class DetectionRuleConfig:
    rule_id: str
    rule_name: str
    rule_type: str
    event_types: tuple[str, ...]
    enabled: bool
    threshold: int
    time_window_seconds: int
    sustained_seconds: int | None
    cooldown_seconds: int
    severity: str
    group_by: str
    distinct_by: str | None
    incident_type: str
    title: str
    description: str
    recommended_action: str
    area: str
    config: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ServiceConfig:
    unit: str
    severity: str = "medium"


@dataclass(frozen=True, slots=True)
class HostMonitorConfig:
    enabled: bool = True
    interval_seconds: int = 15
    heartbeat_seconds: int = 60
    process_limit: int = 10
    services: tuple[ServiceConfig, ...] = ()
    firewall_files: tuple[Path, ...] = ()


@dataclass(frozen=True, slots=True)
class MikrotikConfig:
    enabled: bool = False
    source_id: str = "mikrotik-edge-01"
    host: str = "10.11.200.2"
    port: int = 22
    username: str = "vistra-monitor"
    private_key_path: Path = Path("/etc/vistra-security-monitor/mikrotik_id_ed25519")
    known_hosts_path: Path = Path("/etc/vistra-security-monitor/mikrotik_known_hosts")
    connect_timeout_seconds: int = 10
    history_file: Path = Path("/var/lib/vistra-security-monitor/mikrotik-history.json")
    history_limit: int = 60
    traffic_interfaces: tuple[str, ...] = ("ether1",)
    security_enabled: bool = False
    security_poll_interval_seconds: int = 15
    security_start_at_end: bool = True
    firewall_log_prefixes: tuple[str, ...] = ("VISTRA-DROP",)


@dataclass(frozen=True, slots=True)
class MonitorConfig:
    aws: AwsConfig
    sources: tuple[SourceConfig, ...]
    rules: tuple[RuleConfig, ...]
    normal_area: str
    state_file: Path
    metrics_history_file: Path
    metrics_history_limit: int
    metrics_source_id: str | None = None
    collector_id: str = "vps"
    cursor_dir: Path = Path("/var/lib/vistra-security-monitor/cursors")
    detection_rules: tuple[DetectionRuleConfig, ...] = ()
    host_monitor: HostMonitorConfig = field(default_factory=HostMonitorConfig)
    mikrotik: MikrotikConfig = field(default_factory=MikrotikConfig)


def _text(value: object, name: str, *, maximum: int, identifier: bool = False) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"{name} must be a string")
    value = value.strip()
    if not value or len(value) > maximum:
        raise ConfigError(f"{name} must contain 1 to {maximum} characters")
    if any(ord(character) < 32 for character in value):
        raise ConfigError(f"{name} contains a control character")
    if identifier and not IDENTIFIER_PATTERN.fullmatch(value):
        raise ConfigError(f"{name} contains unsupported characters")
    return value


def _positive_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ConfigError(f"{name} must be greater than zero")
    return float(value)


def _positive_integer(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError(f"{name} must be a positive integer")
    return value


def _topic(value: object, name: str) -> str:
    topic = _text(value, name, maximum=256)
    if any(character in topic for character in ("#", "+", "\x00")):
        raise ConfigError(f"{name} must be a concrete MQTT topic")
    return topic


def _absolute_path(value: object, name: str) -> Path:
    path_value = _text(value, name, maximum=1024)
    if not (
        Path(path_value).is_absolute()
        or PurePosixPath(path_value).is_absolute()
    ):
        raise ConfigError(f"{name} must be absolute")
    return Path(path_value).expanduser()


def _environment_boolean(name: str, fallback: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return fallback
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{name} must be true or false")


def _optional_certificate_path(name: str) -> Path | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise ConfigError(f"{name} must be an absolute path")
    if not path.is_file():
        raise ConfigError(f"{name} does not exist or is not a file")
    return path


def _aws_config(raw: object) -> AwsConfig:
    if not isinstance(raw, dict):
        raise ConfigError("aws must be an object")

    region = _text(
        os.getenv("AWS_DEFAULT_REGION", str(raw.get("region", "us-east-1"))),
        "aws.region",
        maximum=32,
    )
    endpoint = _text(
        os.getenv("AWS_IOT_ENDPOINT", str(raw.get("endpoint", ""))),
        "aws.endpoint",
        maximum=253,
    )
    parsed = urlparse(endpoint if "://" in endpoint else f"//{endpoint}")
    if (
        (parsed.scheme and parsed.scheme != "https")
        or not parsed.hostname
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
        or parsed.port
    ):
        raise ConfigError("aws.endpoint must be an HTTPS AWS IoT hostname without a path")

    command_topic = _topic(
        os.getenv(
            "AWS_IOT_COMMAND_TOPIC",
            str(raw.get("command_topic", "monitoring/esp8266/command")),
        ),
        "aws.command_topic",
    )
    alert_topic = _topic(
        os.getenv(
            "AWS_IOT_ALERT_TOPIC",
            str(raw.get("alert_topic", "monitoring/security/alert")),
        ),
        "aws.alert_topic",
    )
    control_topic = _topic(
        os.getenv(
            "AWS_IOT_CONTROL_TOPIC",
            str(raw.get("control_topic", "monitoring/security/control")),
        ),
        "aws.control_topic",
    )
    metrics_topic = _topic(
        os.getenv(
            "AWS_IOT_METRICS_TOPIC",
            str(raw.get("metrics_topic", "monitoring/vps/metrics")),
        ),
        "aws.metrics_topic",
    )
    mikrotik_metrics_topic = _topic(
        os.getenv(
            "AWS_IOT_MIKROTIK_METRICS_TOPIC",
            str(raw.get("mikrotik_metrics_topic", "monitoring/mikrotik/metrics")),
        ),
        "aws.mikrotik_metrics_topic",
    )
    if len(
        {command_topic, alert_topic, control_topic, metrics_topic, mikrotik_metrics_topic}
    ) != 5:
        raise ConfigError("all configured AWS IoT topics must be different")

    client_id = _text(
        os.getenv(
            "AWS_IOT_MONITOR_CLIENT_ID",
            str(raw.get("client_id", "vistra-security-monitor")),
        ),
        "aws.client_id",
        maximum=128,
        identifier=True,
    )

    dry_run = raw.get("dry_run", False)
    if not isinstance(dry_run, bool):
        raise ConfigError("aws.dry_run must be true or false")

    mqtt_auth = os.getenv("AWS_IOT_MQTT_AUTH", "iam").strip().lower()
    if mqtt_auth not in {"iam", "mtls"}:
        raise ConfigError("AWS_IOT_MQTT_AUTH must be either iam or mtls")
    certificate_paths = (
        _optional_certificate_path("AWS_IOT_CERT_PATH"),
        _optional_certificate_path("AWS_IOT_PRIVATE_KEY_PATH"),
        _optional_certificate_path("AWS_IOT_ROOT_CA_PATH"),
    )
    configured_paths = [path is not None for path in certificate_paths]
    if any(configured_paths) and not all(configured_paths):
        raise ConfigError(
            "AWS_IOT_CERT_PATH, AWS_IOT_PRIVATE_KEY_PATH, and "
            "AWS_IOT_ROOT_CA_PATH must be configured together"
        )
    if mqtt_auth == "mtls" and not all(configured_paths):
        raise ConfigError(
            "AWS_IOT_MQTT_AUTH=mtls requires AWS_IOT_CERT_PATH, "
            "AWS_IOT_PRIVATE_KEY_PATH, and AWS_IOT_ROOT_CA_PATH"
        )
    if mqtt_auth == "mtls" and len(client_id) > 96:
        raise ConfigError("aws.client_id must not exceed 96 characters in mTLS mode")

    return AwsConfig(
        region=region,
        endpoint=parsed.hostname,
        client_id=client_id,
        command_topic=command_topic,
        alert_topic=alert_topic,
        control_topic=control_topic,
        metrics_topic=metrics_topic,
        dry_run=_environment_boolean("VISTRA_MONITOR_DRY_RUN", dry_run),
        mikrotik_metrics_topic=mikrotik_metrics_topic,
        mqtt_auth=mqtt_auth,
        cert_path=certificate_paths[0],
        private_key_path=certificate_paths[1],
        root_ca_path=certificate_paths[2],
    )


def _mikrotik_config(raw: object) -> MikrotikConfig:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError("mikrotik must be an object")

    raw_enabled = raw.get("enabled", False)
    if not isinstance(raw_enabled, bool):
        raise ConfigError("mikrotik.enabled must be true or false")
    enabled = _environment_boolean("MIKROTIK_ENABLED", raw_enabled)
    source_id = _text(
        os.getenv("MIKROTIK_SOURCE_ID", str(raw.get("source_id", "mikrotik-edge-01"))),
        "mikrotik.source_id",
        maximum=64,
        identifier=True,
    )
    host = _text(
        os.getenv("MIKROTIK_HOST", str(raw.get("host", "10.11.200.2"))),
        "mikrotik.host",
        maximum=253,
    )
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not re.fullmatch(
            r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?",
            host,
        ):
            raise ConfigError("mikrotik.host must be a hostname or IP address")
    username = _text(
        os.getenv("MIKROTIK_USERNAME", str(raw.get("username", "vistra-monitor"))),
        "mikrotik.username",
        maximum=64,
        identifier=True,
    )
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9._-]*", username):
        raise ConfigError("mikrotik.username contains unsupported SSH characters")
    if enabled and username.casefold() == "admin":
        raise ConfigError("mikrotik.username must use a dedicated non-admin account")

    def integer_setting(environment: str, key: str, default: int, maximum: int) -> int:
        value: object = os.getenv(environment, str(raw.get(key, default)))
        try:
            parsed = int(value)
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"mikrotik.{key} must be an integer") from exc
        if not 1 <= parsed <= maximum:
            raise ConfigError(f"mikrotik.{key} must be between 1 and {maximum}")
        return parsed

    private_key_path = _absolute_path(
        os.getenv(
            "MIKROTIK_PRIVATE_KEY_PATH",
            str(
                raw.get(
                    "private_key_path",
                    "/etc/vistra-security-monitor/mikrotik_id_ed25519",
                )
            ),
        ),
        "mikrotik.private_key_path",
    )
    known_hosts_path = _absolute_path(
        os.getenv(
            "MIKROTIK_KNOWN_HOSTS_PATH",
            str(
                raw.get(
                    "known_hosts_path",
                    "/etc/vistra-security-monitor/mikrotik_known_hosts",
                )
            ),
        ),
        "mikrotik.known_hosts_path",
    )
    history_file = _absolute_path(
        raw.get(
            "history_file",
            "/var/lib/vistra-security-monitor/mikrotik-history.json",
        ),
        "mikrotik.history_file",
    )
    history_limit = integer_setting("MIKROTIK_HISTORY_LIMIT", "history_limit", 60, 120)
    raw_interfaces = raw.get("traffic_interfaces", ["ether1"])
    if not isinstance(raw_interfaces, list) or not 1 <= len(raw_interfaces) <= 16:
        raise ConfigError("mikrotik.traffic_interfaces must contain 1 to 16 names")
    traffic_interfaces = tuple(
        _text(value, "mikrotik.traffic_interfaces", maximum=64, identifier=True)
        for value in raw_interfaces
    )
    if len(set(traffic_interfaces)) != len(traffic_interfaces):
        raise ConfigError("mikrotik.traffic_interfaces must be unique")

    raw_security_enabled = raw.get("security_enabled", False)
    if not isinstance(raw_security_enabled, bool):
        raise ConfigError("mikrotik.security_enabled must be true or false")
    security_enabled = _environment_boolean(
        "MIKROTIK_SECURITY_ENABLED", raw_security_enabled
    )
    raw_start_at_end = raw.get("security_start_at_end", True)
    if not isinstance(raw_start_at_end, bool):
        raise ConfigError("mikrotik.security_start_at_end must be true or false")
    raw_firewall_prefixes = raw.get("firewall_log_prefixes", ["VISTRA-DROP"])
    if not isinstance(raw_firewall_prefixes, list) or len(raw_firewall_prefixes) > 16:
        raise ConfigError("mikrotik.firewall_log_prefixes must be a bounded array")
    firewall_log_prefixes = tuple(
        _text(
            value,
            f"mikrotik.firewall_log_prefixes[{index}]",
            maximum=64,
        )
        for index, value in enumerate(raw_firewall_prefixes)
    )
    if any(
        not re.fullmatch(r"[A-Za-z0-9_.:-]+", value)
        for value in firewall_log_prefixes
    ):
        raise ConfigError(
            "mikrotik.firewall_log_prefixes may contain only letters, numbers, . _ : and -"
        )
    if len({value.casefold() for value in firewall_log_prefixes}) != len(
        firewall_log_prefixes
    ):
        raise ConfigError("mikrotik.firewall_log_prefixes must be unique")
    if enabled:
        for name, path in (
            ("private_key_path", private_key_path),
            ("known_hosts_path", known_hosts_path),
        ):
            if not path.is_file():
                raise ConfigError(f"mikrotik.{name} does not exist or is not a file")

    security_poll_interval = integer_setting(
        "MIKROTIK_SECURITY_POLL_INTERVAL",
        "security_poll_interval_seconds",
        15,
        60,
    )
    if security_poll_interval < 10:
        raise ConfigError(
            "mikrotik.security_poll_interval_seconds must be between 10 and 60"
        )

    return MikrotikConfig(
        enabled=enabled,
        source_id=source_id,
        host=host,
        port=integer_setting("MIKROTIK_PORT", "port", 22, 65535),
        username=username,
        private_key_path=private_key_path,
        known_hosts_path=known_hosts_path,
        connect_timeout_seconds=integer_setting(
            "MIKROTIK_CONNECT_TIMEOUT", "connect_timeout_seconds", 10, 120
        ),
        history_file=history_file,
        history_limit=history_limit,
        traffic_interfaces=traffic_interfaces,
        security_enabled=security_enabled,
        security_poll_interval_seconds=security_poll_interval,
        security_start_at_end=raw_start_at_end,
        firewall_log_prefixes=firewall_log_prefixes,
    )


def _source_config(raw: object, index: int) -> SourceConfig:
    if not isinstance(raw, dict):
        raise ConfigError(f"sources[{index}] must be an object")
    source_id = _text(raw.get("id"), f"sources[{index}].id", maximum=64, identifier=True)
    source_type = _text(raw.get("type"), f"sources[{index}].type", maximum=16).lower()
    if source_type not in {"journal", "file", "journal_or_file"}:
        raise ConfigError(
            f"sources[{index}].type must be journal, file, or journal_or_file"
        )

    if source_type in {"journal", "journal_or_file"}:
        raw_units = raw.get("units", [])
        if not isinstance(raw_units, list) or not all(isinstance(unit, str) for unit in raw_units):
            raise ConfigError(f"sources[{index}].units must be a string array")
        units = tuple(
            _text(unit, f"sources[{index}].units", maximum=128) for unit in raw_units
        )
        if any(
            not re.fullmatch(r"[A-Za-z0-9_.@:-]+\.service", unit)
            for unit in units
        ):
            raise ConfigError(f"sources[{index}].units contains an invalid service unit")
        raw_matches = raw.get("matches", [])
        if not isinstance(raw_matches, list) or not all(
            isinstance(match, str) for match in raw_matches
        ):
            raise ConfigError(f"sources[{index}].matches must be a string array")
        matches = tuple(
            _text(match, f"sources[{index}].matches", maximum=256)
            for match in raw_matches
        )
        if any(
            not re.fullmatch(r"[A-Z0-9_]+=[^\s=]{1,200}", match)
            for match in matches
        ):
            raise ConfigError(f"sources[{index}].matches must use JOURNAL_FIELD=value")
        if not units and not matches:
            raise ConfigError(
                f"sources[{index}] must restrict journal input with units or matches"
            )
        path: str | None = None
        start_at_end = True
        if source_type == "journal_or_file":
            path = _text(raw.get("path"), f"sources[{index}].path", maximum=1024)
            if not (Path(path).is_absolute() or PurePosixPath(path).is_absolute()):
                raise ConfigError(f"sources[{index}].path must be absolute")
            start_at_end = raw.get("start_at_end", True)
            if not isinstance(start_at_end, bool):
                raise ConfigError(f"sources[{index}].start_at_end must be true or false")
        return SourceConfig(
            source_id=source_id,
            source_type=source_type,
            units=units,
            matches=matches,
            path=path,
            start_at_end=start_at_end,
        )

    path = _text(raw.get("path"), f"sources[{index}].path", maximum=1024)
    if not (Path(path).is_absolute() or PurePosixPath(path).is_absolute()):
        raise ConfigError(f"sources[{index}].path must be absolute")
    start_at_end = raw.get("start_at_end", True)
    if not isinstance(start_at_end, bool):
        raise ConfigError(f"sources[{index}].start_at_end must be true or false")
    return SourceConfig(
        source_id=source_id,
        source_type=source_type,
        path=path,
        start_at_end=start_at_end,
    )


def _rule_config(raw: object, index: int, source_ids: set[str]) -> RuleConfig:
    if not isinstance(raw, dict):
        raise ConfigError(f"rules[{index}] must be an object")
    prefix = f"rules[{index}]"
    rule_id = _text(raw.get("id"), f"{prefix}.id", maximum=64, identifier=True)

    raw_sources = raw.get("sources")
    if not isinstance(raw_sources, list) or not raw_sources:
        raise ConfigError(f"{prefix}.sources must be a non-empty array")
    sources = tuple(
        _text(source, f"{prefix}.sources", maximum=64, identifier=True)
        for source in raw_sources
    )
    unknown_sources = set(sources) - source_ids
    if unknown_sources:
        raise ConfigError(f"{prefix} references unknown sources: {sorted(unknown_sources)}")

    pattern = _text(raw.get("pattern"), f"{prefix}.pattern", maximum=2048)
    ignore_case = raw.get("ignore_case", True)
    if not isinstance(ignore_case, bool):
        raise ConfigError(f"{prefix}.ignore_case must be true or false")
    try:
        compiled = re.compile(pattern, re.IGNORECASE if ignore_case else 0)
    except re.error as exc:
        raise ConfigError(f"{prefix}.pattern is invalid: {exc}") from exc

    group_by = raw.get("group_by")
    if group_by is not None:
        group_by = _text(group_by, f"{prefix}.group_by", maximum=64, identifier=True)
        if group_by not in compiled.groupindex:
            raise ConfigError(f"{prefix}.group_by must name a regex capture group")

    area = _text(raw.get("area"), f"{prefix}.area", maximum=32)
    event_type = _text(
        raw.get("event_type"),
        f"{prefix}.event_type",
        maximum=64,
        identifier=True,
    )
    severity = _text(raw.get("severity"), f"{prefix}.severity", maximum=8).lower()
    if severity not in SEVERITIES:
        raise ConfigError(f"{prefix}.severity must be low, medium, high, or critical")

    classification = _text(
        raw.get("classification", "observed"),
        f"{prefix}.classification",
        maximum=32,
        identifier=True,
    ).lower()
    if classification not in {"observed", "suspicious", "anomaly", "threat", "state"}:
        raise ConfigError(f"{prefix}.classification is invalid")

    return RuleConfig(
        rule_id=rule_id,
        sources=sources,
        pattern=pattern,
        ignore_case=ignore_case,
        group_by=group_by,
        area=area,
        event_type=event_type,
        severity=severity,
        threshold=_positive_integer(raw.get("threshold", 1), f"{prefix}.threshold"),
        window_seconds=_positive_number(
            raw.get("window_seconds", 60), f"{prefix}.window_seconds"
        ),
        cooldown_seconds=_positive_number(
            raw.get("cooldown_seconds", 300), f"{prefix}.cooldown_seconds"
        ),
        message=_text(raw.get("message"), f"{prefix}.message", maximum=300),
        classification=classification,
    )


def _detection_rule_config(raw: object, index: int) -> DetectionRuleConfig:
    if not isinstance(raw, dict):
        raise ConfigError(f"detection_rules[{index}] must be an object")
    prefix = f"detection_rules[{index}]"
    rule_id = _text(raw.get("id"), f"{prefix}.id", maximum=64, identifier=True)
    rule_name = _text(
        raw.get("name", rule_id.replace("-", " ").title()),
        f"{prefix}.name",
        maximum=160,
    )
    rule_type = _text(
        raw.get("type", "threshold"),
        f"{prefix}.type",
        maximum=32,
        identifier=True,
    ).lower()
    if rule_type not in {
        "threshold",
        "distinct_threshold",
        "authentication_sequence",
        "sustained_threshold",
        "state_change",
    }:
        raise ConfigError(f"{prefix}.type is unsupported")

    raw_event_types = raw.get("event_types")
    if not isinstance(raw_event_types, list) or not raw_event_types:
        raise ConfigError(f"{prefix}.event_types must be a non-empty array")
    event_types = tuple(
        _text(item, f"{prefix}.event_types", maximum=64, identifier=True)
        for item in raw_event_types
    )
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ConfigError(f"{prefix}.enabled must be true or false")
    threshold = _positive_integer(raw.get("threshold", 1), f"{prefix}.threshold")
    time_window_seconds = _positive_integer(
        raw.get("time_window_seconds", 60), f"{prefix}.time_window_seconds"
    )
    raw_sustained = raw.get("sustained_seconds")
    sustained_seconds = (
        _positive_integer(raw_sustained, f"{prefix}.sustained_seconds")
        if raw_sustained is not None
        else None
    )
    if rule_type == "sustained_threshold" and sustained_seconds is None:
        raise ConfigError(f"{prefix}.sustained_seconds is required")
    cooldown_seconds = _positive_integer(
        raw.get("cooldown_seconds", max(60, time_window_seconds)),
        f"{prefix}.cooldown_seconds",
    )
    severity = _text(raw.get("severity"), f"{prefix}.severity", maximum=8).lower()
    if severity not in SEVERITIES:
        raise ConfigError(f"{prefix}.severity is invalid")
    group_by = _text(
        raw.get("group_by", "global"),
        f"{prefix}.group_by",
        maximum=32,
        identifier=True,
    )
    if group_by not in {
        "global",
        "source_ip",
        "username",
        "target_service",
        "destination_port",
    }:
        raise ConfigError(f"{prefix}.group_by is unsupported")
    raw_distinct = raw.get("distinct_by")
    distinct_by = (
        _text(
            raw_distinct,
            f"{prefix}.distinct_by",
            maximum=32,
            identifier=True,
        )
        if raw_distinct is not None
        else None
    )
    if rule_type == "distinct_threshold" and distinct_by not in {
        "destination_port",
        "source_ip",
        "username",
        "target_service",
        "protocol",
    }:
        raise ConfigError(f"{prefix}.distinct_by is required and unsupported")
    raw_config = raw.get("config", {})
    if not isinstance(raw_config, dict):
        raise ConfigError(f"{prefix}.config must be an object")
    if len(json.dumps(raw_config, separators=(",", ":")).encode("utf-8")) > 8_192:
        raise ConfigError(f"{prefix}.config is too large")

    return DetectionRuleConfig(
        rule_id=rule_id,
        rule_name=rule_name,
        rule_type=rule_type,
        event_types=event_types,
        enabled=enabled,
        threshold=threshold,
        time_window_seconds=time_window_seconds,
        sustained_seconds=sustained_seconds,
        cooldown_seconds=cooldown_seconds,
        severity=severity,
        group_by=group_by,
        distinct_by=distinct_by,
        incident_type=_text(
            raw.get("incident_type", rule_id.replace("-", "_")),
            f"{prefix}.incident_type",
            maximum=64,
            identifier=True,
        ),
        title=_text(raw.get("title", rule_name), f"{prefix}.title", maximum=200),
        description=_text(
            raw.get("description", rule_name), f"{prefix}.description", maximum=500
        ),
        recommended_action=_text(
            raw.get("recommended_action", "Review the supporting evidence."),
            f"{prefix}.recommended_action",
            maximum=2_000,
        ),
        area=_text(raw.get("area", "VPS-SECURITY"), f"{prefix}.area", maximum=32),
        config=dict(raw_config),
    )


def _legacy_detection_rules(rules: tuple[RuleConfig, ...]) -> tuple[DetectionRuleConfig, ...]:
    return tuple(
        DetectionRuleConfig(
            rule_id=rule.rule_id,
            rule_name=rule.rule_id.replace("-", " ").title(),
            rule_type="threshold",
            event_types=(rule.event_type,),
            enabled=True,
            threshold=rule.threshold,
            time_window_seconds=max(1, int(rule.window_seconds)),
            sustained_seconds=None,
            cooldown_seconds=max(1, int(rule.cooldown_seconds)),
            severity=rule.severity,
            group_by=rule.group_by or "global",
            distinct_by=None,
            incident_type=rule.event_type,
            title=rule.message,
            description=rule.message,
            recommended_action="Review the supporting system logs and verify whether the activity is expected.",
            area=rule.area,
        )
        for rule in rules
    )


def _host_monitor_config(raw: object) -> HostMonitorConfig:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError("host_monitor must be an object")
    enabled = raw.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ConfigError("host_monitor.enabled must be true or false")
    interval = _positive_integer(raw.get("interval_seconds", 15), "host_monitor.interval_seconds")
    heartbeat = _positive_integer(
        raw.get("heartbeat_seconds", 60), "host_monitor.heartbeat_seconds"
    )
    if interval < 5 or interval > 300:
        raise ConfigError("host_monitor.interval_seconds must be between 5 and 300")
    if heartbeat < 15 or heartbeat > 3_600:
        raise ConfigError("host_monitor.heartbeat_seconds must be between 15 and 3600")
    process_limit = _positive_integer(raw.get("process_limit", 10), "host_monitor.process_limit")
    if process_limit > 50:
        raise ConfigError("host_monitor.process_limit must not exceed 50")

    raw_services = raw.get(
        "services",
        [
            {"unit": "ssh.service", "severity": "high"},
            {"unit": "ufw.service", "severity": "medium"},
            {"unit": "nginx.service", "severity": "medium"},
            {"unit": "apache2.service", "severity": "medium"},
            {"unit": "docker.service", "severity": "medium"},
        ],
    )
    if not isinstance(raw_services, list) or len(raw_services) > 50:
        raise ConfigError("host_monitor.services must be a bounded array")
    services: list[ServiceConfig] = []
    for index, item in enumerate(raw_services):
        if isinstance(item, str):
            unit = item
            severity = "medium"
        elif isinstance(item, dict):
            unit = item.get("unit")
            severity = item.get("severity", "medium")
        else:
            raise ConfigError(f"host_monitor.services[{index}] is invalid")
        normalized_unit = _text(
            unit,
            f"host_monitor.services[{index}].unit",
            maximum=128,
            identifier=True,
        )
        if not normalized_unit.endswith(".service"):
            raise ConfigError(f"host_monitor.services[{index}].unit must end in .service")
        normalized_severity = _text(
            severity, f"host_monitor.services[{index}].severity", maximum=8
        ).lower()
        if normalized_severity not in SEVERITIES:
            raise ConfigError(f"host_monitor.services[{index}].severity is invalid")
        services.append(ServiceConfig(unit=normalized_unit, severity=normalized_severity))

    raw_firewall_files = raw.get(
        "firewall_files",
        ["/etc/ufw/user.rules", "/etc/ufw/user6.rules"],
    )
    if not isinstance(raw_firewall_files, list) or len(raw_firewall_files) > 20:
        raise ConfigError("host_monitor.firewall_files must be a bounded array")
    firewall_files = tuple(
        _absolute_path(item, f"host_monitor.firewall_files[{index}]")
        for index, item in enumerate(raw_firewall_files)
    )
    return HostMonitorConfig(
        enabled=enabled,
        interval_seconds=interval,
        heartbeat_seconds=heartbeat,
        process_limit=process_limit,
        services=tuple(services),
        firewall_files=firewall_files,
    )


def load_config(path: str | Path) -> MonitorConfig:
    config_path = Path(path).expanduser().resolve()
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigError(f"could not read configuration: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(f"configuration is not valid JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("configuration root must be an object")

    raw_sources = raw.get("sources")
    if not isinstance(raw_sources, list) or not raw_sources:
        raise ConfigError("sources must be a non-empty array")
    sources = tuple(_source_config(source, index) for index, source in enumerate(raw_sources))
    source_ids = {source.source_id for source in sources}
    if len(source_ids) != len(sources):
        raise ConfigError("source IDs must be unique")

    raw_rules = raw.get("rules")
    if not isinstance(raw_rules, list) or not raw_rules:
        raise ConfigError("rules must be a non-empty array")
    rules = tuple(
        _rule_config(rule, index, source_ids) for index, rule in enumerate(raw_rules)
    )
    if len({rule.rule_id for rule in rules}) != len(rules):
        raise ConfigError("rule IDs must be unique")

    raw_detection_rules = raw.get("detection_rules")
    if raw_detection_rules is None:
        detection_rules = _legacy_detection_rules(rules)
    else:
        if not isinstance(raw_detection_rules, list) or not raw_detection_rules:
            raise ConfigError("detection_rules must be a non-empty array")
        detection_rules = tuple(
            _detection_rule_config(rule, index)
            for index, rule in enumerate(raw_detection_rules)
        )
    if len({rule.rule_id for rule in detection_rules}) != len(detection_rules):
        raise ConfigError("detection rule IDs must be unique")

    normal_area = _text(raw.get("normal_area", "VPS"), "normal_area", maximum=32)
    state_file = _absolute_path(
        raw.get("state_file", "/var/lib/vistra-security-monitor/state.json"),
        "state_file",
    )
    metrics_history_file = _absolute_path(
        raw.get(
            "metrics_history_file",
            "/var/lib/vistra-security-monitor/metrics-history.json",
        ),
        "metrics_history_file",
    )
    metrics_history_limit = _positive_integer(
        raw.get("metrics_history_limit", 288),
        "metrics_history_limit",
    )
    if metrics_history_limit > 288:
        raise ConfigError("metrics_history_limit must not exceed 288 samples")

    raw_metrics_source_id = os.getenv(
        "VISTRA_METRICS_SOURCE_ID",
        str(raw.get("metrics_source_id", "")),
    ).strip()
    metrics_source_id = (
        _text(
            raw_metrics_source_id,
            "metrics_source_id",
            maximum=64,
            identifier=True,
        )
        if raw_metrics_source_id
        else None
    )

    aws = _aws_config(raw.get("aws"))
    collector_id = _text(
        os.getenv(
            "VISTRA_COLLECTOR_ID",
            str(raw.get("collector_id", metrics_source_id or aws.client_id)),
        ),
        "collector_id",
        maximum=64,
        identifier=True,
    )
    cursor_dir = _absolute_path(
        raw.get("cursor_dir", "/var/lib/vistra-security-monitor/cursors"),
        "cursor_dir",
    )

    mikrotik = _mikrotik_config(raw.get("mikrotik"))
    if (
        mikrotik.enabled
        and mikrotik.security_enabled
        and mikrotik.source_id == collector_id
    ):
        raise ConfigError(
            "mikrotik.source_id must differ from collector_id when security collection is enabled"
        )

    return MonitorConfig(
        aws=aws,
        sources=sources,
        rules=rules,
        normal_area=normal_area,
        state_file=state_file,
        metrics_history_file=metrics_history_file,
        metrics_history_limit=metrics_history_limit,
        metrics_source_id=metrics_source_id,
        collector_id=collector_id,
        cursor_dir=cursor_dir,
        detection_rules=detection_rules,
        host_monitor=_host_monitor_config(raw.get("host_monitor")),
        mikrotik=mikrotik,
    )
