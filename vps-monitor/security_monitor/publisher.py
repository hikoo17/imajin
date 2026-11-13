"""AWS IoT publishing through IAM or a dedicated mTLS certificate."""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any
from uuid import uuid4

from .config import AwsConfig


logger = logging.getLogger(__name__)


class PublishError(RuntimeError):
    pass


class AwsIotPublisher:
    def __init__(self, config: AwsConfig) -> None:
        self.config = config
        self._client: Any = None
        self._mqtt_connection: Any = None

    def _get_client(self) -> Any:
        if self._client is None:
            import boto3
            from botocore.config import Config

            self._client = boto3.client(
                "iot-data",
                region_name=self.config.region,
                endpoint_url=f"https://{self.config.endpoint}",
                config=Config(
                    connect_timeout=5,
                    read_timeout=10,
                    retries={"max_attempts": 3, "mode": "standard"},
                ),
            )
        return self._client

    def _get_mqtt_connection(self) -> Any:
        if self._mqtt_connection is not None:
            return self._mqtt_connection

        from awsiot import mqtt_connection_builder

        if not all(
            (
                self.config.cert_path,
                self.config.private_key_path,
                self.config.root_ca_path,
            )
        ):
            raise PublishError("mTLS certificate paths are not configured")

        suffix = f"-publish-{os.getpid()}-{uuid4().hex[:8]}"
        client_id = f"{self.config.client_id}{suffix}"
        connection = mqtt_connection_builder.mtls_from_path(
            endpoint=self.config.endpoint,
            cert_filepath=str(self.config.cert_path),
            pri_key_filepath=str(self.config.private_key_path),
            ca_filepath=str(self.config.root_ca_path),
            client_id=client_id,
            clean_session=True,
            keep_alive_secs=30,
        )
        connection.connect().result(timeout=15)
        self._mqtt_connection = connection
        return connection

    def _reset_mqtt_connection(self) -> None:
        connection = self._mqtt_connection
        self._mqtt_connection = None
        if connection is None:
            return
        try:
            connection.disconnect().result(timeout=3)
        except Exception:
            pass

    def _publish(self, topic: str, payload: dict[str, Any], *, retain: bool) -> None:
        encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        if self.config.dry_run:
            logger.info("DRY RUN publish topic=%s payload=%s", topic, encoded.decode("utf-8"))
            return

        last_error: Exception | None = None
        for attempt in range(1, 4):
            try:
                if self.config.mqtt_auth == "mtls":
                    from awscrt import mqtt

                    publish_future, _ = self._get_mqtt_connection().publish(
                        topic=topic,
                        qos=mqtt.QoS.AT_LEAST_ONCE,
                        retain=retain,
                        payload=encoded,
                    )
                    publish_future.result(timeout=15)
                else:
                    self._get_client().publish(
                        topic=topic,
                        qos=1,
                        retain=retain,
                        payload=encoded,
                    )
                return
            except Exception as exc:  # AWS SDK exceptions share no stable local base class.
                last_error = exc
                if self.config.mqtt_auth == "mtls":
                    self._reset_mqtt_connection()
                logger.warning(
                    "AWS IoT publish attempt %d failed: %s",
                    attempt,
                    type(exc).__name__,
                )
                if attempt < 3:
                    time.sleep(attempt)
        raise PublishError(f"could not publish to AWS IoT topic {topic}") from last_error

    def close(self) -> None:
        self._reset_mqtt_connection()

    def publish_activity(self, activity: str, area: str) -> None:
        self._publish(
            self.config.command_topic,
            {"activity": activity, "area": area},
            retain=True,
        )

    def publish_event(self, event: dict[str, Any]) -> None:
        self._publish(self.config.alert_topic, event, retain=False)

    def publish_security(self, payload: dict[str, Any], *, retain: bool = False) -> None:
        """Publish a bounded, versioned security envelope."""
        if payload.get("schema_version") != 2:
            raise PublishError("security payload schema_version must be 2")
        encoded_size = len(
            json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        )
        if encoded_size > 128_000:
            raise PublishError("security payload exceeds the safe MQTT size")
        self._publish(self.config.alert_topic, payload, retain=retain)

    def publish_metrics(self, metrics: dict[str, Any]) -> None:
        self._publish(self.config.metrics_topic, metrics, retain=True)

    def publish_mikrotik_metrics(self, metrics: dict[str, Any]) -> None:
        self._publish(self.config.mikrotik_metrics_topic, metrics, retain=True)
