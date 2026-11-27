"""Environment-backed configuration for the local FastAPI proxy."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _positive_float(name: str, default: float) -> float:
    raw_value = os.getenv(name, str(default)).strip()
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number") from exc
    if value <= 0:
        raise ValueError(f"{name} must be greater than zero")
    return value


def _positive_integer(name: str, default: int, *, maximum: int) -> int:
    raw_value = os.getenv(name, str(default)).strip()
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value < 1 or value > maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}")
    return value


def _boolean(name: str, default: bool) -> bool:
    raw_value = os.getenv(name, str(default)).strip().lower()
    if raw_value in {"1", "true", "yes", "on"}:
        return True
    if raw_value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be true or false")


def _api_url() -> str:
    value = os.getenv("HERMES_API_URL", "http://127.0.0.1:8642/v1").strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("HERMES_API_URL must be a valid HTTP or HTTPS URL")
    return value


def _frontend_origins() -> tuple[str, ...]:
    raw_value = os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    )
    return tuple(origin.strip().rstrip("/") for origin in raw_value.split(",") if origin.strip())


def _database_url() -> str:
    value = os.getenv("DATABASE_URL", "").strip()
    if not value:
        raise ValueError("DATABASE_URL must be configured for MySQL authentication storage")
    parsed = urlparse(value)
    if parsed.scheme == "mysql+pymysql" and parsed.hostname and parsed.path not in {"", "/"}:
        return value
    if (
        os.getenv("APP_ENV", "").strip().lower() == "test"
        and parsed.scheme == "sqlite+pysqlite"
    ):
        return value
    raise ValueError("DATABASE_URL must use mysql+pymysql and include a database name")


def _cookie_name() -> str:
    value = os.getenv("AUTH_COOKIE_NAME", "vistra_session").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("AUTH_COOKIE_NAME contains unsupported characters")
    return value


def _region(name: str, default: str) -> str:
    value = os.getenv(name, default).strip()
    if not re.fullmatch(r"[a-z]{2}(?:-gov)?-[a-z]+-\d", value):
        raise ValueError(f"{name} is not a valid AWS region name")
    return value


def _aws_region() -> str:
    return _region("AWS_DEFAULT_REGION", "us-east-1")


def _backup_s3_bucket() -> str:
    value = os.getenv("BACKUP_S3_BUCKET", "").strip()
    if not value:
        return ""
    if (
        len(value) < 3
        or len(value) > 63
        or not re.fullmatch(r"[a-z0-9][a-z0-9.-]*[a-z0-9]", value)
        or ".." in value
    ):
        raise ValueError("BACKUP_S3_BUCKET is not a valid S3 bucket name")
    return value


def _backup_s3_prefix(name: str, default: str) -> str:
    value = os.getenv(name, default).strip().strip("/")
    if (
        not value
        or len(value) > 128
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9/_-]*", value)
        or "//" in value
        or any(part in {".", ".."} for part in value.split("/"))
    ):
        raise ValueError(f"{name} contains unsupported characters")
    return value


def _aws_iot_endpoint() -> str:
    value = os.getenv(
        "AWS_IOT_ENDPOINT",
        "a306oo8k7b8nx7-ats.iot.us-east-1.amazonaws.com",
    ).strip()
    parsed = urlparse(value if "://" in value else f"//{value}")
    if parsed.scheme and parsed.scheme != "https":
        raise ValueError("AWS_IOT_ENDPOINT must use HTTPS when a scheme is provided")
    if not parsed.hostname or parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ValueError("AWS_IOT_ENDPOINT must be an AWS IoT hostname without a path")
    if parsed.port:
        raise ValueError("AWS_IOT_ENDPOINT must not include a port")
    return parsed.hostname


def _mqtt_topic(name: str, default: str) -> str:
    value = os.getenv(name, default).strip()
    if not value or len(value.encode("utf-8")) > 256:
        raise ValueError(f"{name} must be a non-empty MQTT topic of at most 256 bytes")
    if any(character in value for character in ("#", "+", "\x00")):
        raise ValueError(f"{name} must be a concrete MQTT topic without wildcards")
    return value


def _iot_client_id() -> str:
    value = os.getenv("AWS_IOT_CLIENT_ID", "hermes-dashboard-backend").strip()
    if not value or len(value) > 128 or not re.fullmatch(r"[A-Za-z0-9:_-]+", value):
        raise ValueError("AWS_IOT_CLIENT_ID contains unsupported characters")
    return value


def _optional_path(name: str) -> Path | None:
    value = os.getenv(name, "").strip()
    if not value:
        return None
    path = Path(value).expanduser()
    return path if path.is_absolute() else (BASE_DIR / path).resolve()


def _iot_mqtt_auth() -> str:
    value = os.getenv("AWS_IOT_MQTT_AUTH", "iam").strip().lower()
    if value not in {"iam", "mtls"}:
        raise ValueError("AWS_IOT_MQTT_AUTH must be either iam or mtls")
    return value


def _mqtt_certificate_paths(
    auth_mode: str,
) -> tuple[Path | None, Path | None, Path | None]:
    paths = (
        _optional_path("AWS_IOT_CERT_PATH"),
        _optional_path("AWS_IOT_PRIVATE_KEY_PATH"),
        _optional_path("AWS_IOT_ROOT_CA_PATH"),
    )
    configured = [path is not None for path in paths]
    if any(configured) and not all(configured):
        raise ValueError(
            "AWS_IOT_CERT_PATH, AWS_IOT_PRIVATE_KEY_PATH, and AWS_IOT_ROOT_CA_PATH "
            "must be configured together"
        )
    if auth_mode == "mtls" and not all(configured):
        raise ValueError(
            "AWS_IOT_MQTT_AUTH=mtls requires AWS_IOT_CERT_PATH, "
            "AWS_IOT_PRIVATE_KEY_PATH, and AWS_IOT_ROOT_CA_PATH"
        )
    for path in (item for item in paths if item is not None):
        if not path.is_file():
            raise ValueError(f"AWS IoT certificate file does not exist: {path}")
    return paths


def _validate_static_aws_credentials() -> None:
    access_key = bool(os.getenv("AWS_ACCESS_KEY_ID", "").strip())
    secret_key = bool(os.getenv("AWS_SECRET_ACCESS_KEY", "").strip())
    session_token = bool(os.getenv("AWS_SESSION_TOKEN", "").strip())
    if access_key != secret_key:
        raise ValueError(
            "AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY must be configured together"
        )
    if session_token and not (access_key and secret_key):
        raise ValueError("AWS_SESSION_TOKEN requires static AWS access key credentials")


@dataclass(frozen=True, slots=True)
class Settings:
    hermes_api_url: str
    hermes_api_key: str
    hermes_model: str
    hermes_connect_timeout: float
    hermes_request_timeout: float
    frontend_origins: tuple[str, ...]
    database_url: str
    auth_cookie_name: str
    auth_cookie_secure: bool
    auth_session_hours: int
    initial_admin_username: str
    initial_admin_password: str
    initial_admin_full_name: str
    initial_employee_username: str
    initial_employee_password: str
    initial_employee_full_name: str
    aws_iot_enabled: bool
    aws_region: str
    aws_iot_endpoint: str
    aws_iot_command_topic: str
    aws_iot_status_topic: str
    aws_iot_alert_topic: str
    aws_iot_control_topic: str
    aws_iot_metrics_topic: str
    aws_iot_mikrotik_metrics_topic: str
    aws_iot_client_id: str
    aws_iot_mqtt_auth: str
    aws_iot_cert_path: Path | None
    aws_iot_private_key_path: Path | None
    aws_iot_root_ca_path: Path | None
    aws_iot_connect_timeout: float
    aws_iot_publish_timeout: float
    aws_iot_command_min_interval: float
    aws_iot_metrics_history_limit: int
    backup_s3_bucket: str
    backup_s3_region: str
    backup_s3_routine_prefix: str
    backup_s3_emergency_prefix: str
    backup_s3_list_limit: int
    vps_metrics_retention_days: int
    vps_metrics_stale_seconds: int
    mikrotik_metrics_retention_days: int
    mikrotik_metrics_stale_seconds: int
    security_event_retention_days: int
    security_raw_retention_days: int
    security_collector_stale_seconds: int
    firewall_control_socket: Path | None = None
    max_message_length: int = 65_536
    max_history_messages: int = 100

    @property
    def chat_completions_url(self) -> str:
        return f"{self.hermes_api_url}/chat/completions"

    @property
    def models_url(self) -> str:
        return f"{self.hermes_api_url}/models"

    @property
    def model_options_url(self) -> str:
        base_url = (
            self.hermes_api_url[:-3]
            if self.hermes_api_url.endswith("/v1")
            else self.hermes_api_url
        )
        return f"{base_url}/api/model/options"

    @property
    def hermes_configured(self) -> bool:
        return bool(self.hermes_api_key and self.hermes_api_key != "replace_with_new_secret")

    @property
    def aws_iot_mqtt_configured(self) -> bool:
        return self.aws_iot_enabled and (self.aws_iot_mqtt_auth == "iam" or all(
            (
                self.aws_iot_cert_path,
                self.aws_iot_private_key_path,
                self.aws_iot_root_ca_path,
            )
        ))

    @property
    def aws_iot_mtls_configured(self) -> bool:
        return all(
            (
                self.aws_iot_cert_path,
                self.aws_iot_private_key_path,
                self.aws_iot_root_ca_path,
            )
        )

    @property
    def backup_download_configured(self) -> bool:
        return bool(self.backup_s3_bucket)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    _validate_static_aws_credentials()
    mqtt_auth = _iot_mqtt_auth()
    cert_path, private_key_path, root_ca_path = _mqtt_certificate_paths(mqtt_auth)
    return Settings(
        hermes_api_url=_api_url(),
        hermes_api_key=os.getenv("HERMES_API_KEY", "").strip(),
        hermes_model=os.getenv("HERMES_MODEL", "hermes-agent").strip() or "hermes-agent",
        hermes_connect_timeout=_positive_float("HERMES_CONNECT_TIMEOUT", 5.0),
        hermes_request_timeout=_positive_float("HERMES_REQUEST_TIMEOUT", 180.0),
        frontend_origins=_frontend_origins(),
        database_url=_database_url(),
        auth_cookie_name=_cookie_name(),
        auth_cookie_secure=_boolean("AUTH_COOKIE_SECURE", False),
        auth_session_hours=_positive_integer("AUTH_SESSION_HOURS", 12, maximum=720),
        initial_admin_username=os.getenv("INITIAL_ADMIN_USERNAME", "admin").strip(),
        initial_admin_password=os.getenv("INITIAL_ADMIN_PASSWORD", ""),
        initial_admin_full_name=os.getenv("INITIAL_ADMIN_FULL_NAME", "Administrator").strip(),
        initial_employee_username=os.getenv("INITIAL_EMPLOYEE_USERNAME", "pegawai").strip(),
        initial_employee_password=os.getenv("INITIAL_EMPLOYEE_PASSWORD", ""),
        initial_employee_full_name=os.getenv("INITIAL_EMPLOYEE_FULL_NAME", "Pegawai").strip(),
        aws_iot_enabled=_boolean("AWS_IOT_ENABLED", True),
        aws_region=_aws_region(),
        aws_iot_endpoint=_aws_iot_endpoint(),
        aws_iot_command_topic=_mqtt_topic(
            "AWS_IOT_COMMAND_TOPIC", "monitoring/esp8266/command"
        ),
        aws_iot_status_topic=_mqtt_topic(
            "AWS_IOT_STATUS_TOPIC", "monitoring/esp8266/status"
        ),
        aws_iot_alert_topic=_mqtt_topic(
            "AWS_IOT_ALERT_TOPIC", "monitoring/security/alert"
        ),
        aws_iot_control_topic=_mqtt_topic(
            "AWS_IOT_CONTROL_TOPIC", "monitoring/security/control"
        ),
        aws_iot_metrics_topic=_mqtt_topic(
            "AWS_IOT_METRICS_TOPIC", "monitoring/vps/metrics"
        ),
        aws_iot_mikrotik_metrics_topic=_mqtt_topic(
            "AWS_IOT_MIKROTIK_METRICS_TOPIC", "monitoring/mikrotik/metrics"
        ),
        aws_iot_client_id=_iot_client_id(),
        aws_iot_mqtt_auth=mqtt_auth,
        aws_iot_cert_path=cert_path,
        aws_iot_private_key_path=private_key_path,
        aws_iot_root_ca_path=root_ca_path,
        aws_iot_connect_timeout=_positive_float("AWS_IOT_CONNECT_TIMEOUT", 10.0),
        aws_iot_publish_timeout=_positive_float("AWS_IOT_PUBLISH_TIMEOUT", 10.0),
        aws_iot_command_min_interval=_positive_float(
            "AWS_IOT_COMMAND_MIN_INTERVAL", 0.4
        ),
        aws_iot_metrics_history_limit=_positive_integer(
            "AWS_IOT_METRICS_HISTORY_LIMIT", 288, maximum=288
        ),
        backup_s3_bucket=_backup_s3_bucket(),
        backup_s3_region=_region("BACKUP_S3_REGION", "ap-southeast-1"),
        backup_s3_routine_prefix=_backup_s3_prefix(
            "BACKUP_S3_ROUTINE_PREFIX", "routine"
        ),
        backup_s3_emergency_prefix=_backup_s3_prefix(
            "BACKUP_S3_EMERGENCY_PREFIX", "emergency"
        ),
        backup_s3_list_limit=_positive_integer(
            "BACKUP_S3_LIST_LIMIT", 200, maximum=1000
        ),
        vps_metrics_retention_days=_positive_integer(
            "VPS_METRICS_RETENTION_DAYS", 31, maximum=3650
        ),
        vps_metrics_stale_seconds=_positive_integer(
            "VPS_METRICS_STALE_SECONDS", 900, maximum=86_400
        ),
        mikrotik_metrics_retention_days=_positive_integer(
            "MIKROTIK_METRICS_RETENTION_DAYS", 31, maximum=3650
        ),
        mikrotik_metrics_stale_seconds=_positive_integer(
            "MIKROTIK_METRICS_STALE_SECONDS", 300, maximum=86_400
        ),
        security_event_retention_days=_positive_integer(
            "SECURITY_EVENT_RETENTION_DAYS", 30, maximum=3650
        ),
        security_raw_retention_days=_positive_integer(
            "SECURITY_RAW_RETENTION_DAYS", 7, maximum=365
        ),
        security_collector_stale_seconds=_positive_integer(
            "SECURITY_COLLECTOR_STALE_SECONDS", 180, maximum=86_400
        ),
        firewall_control_socket=_optional_path("FIREWALL_CONTROL_SOCKET"),
    )
