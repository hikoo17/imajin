"""AWS IoT MQTT subscriber for authenticated dashboard control requests."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from .config import AwsConfig


logger = logging.getLogger(__name__)
ControlSink = Callable[[bytes], None]


def run_control_subscriber(
    config: AwsConfig,
    sink: ControlSink,
    stop_event: threading.Event,
) -> None:
    if config.dry_run:
        logger.info("DRY RUN control subscriber disabled")
        stop_event.wait()
        return

    from awscrt import mqtt
    from awsiot import mqtt_connection_builder

    while not stop_event.is_set():
        connection = None
        try:
            def interrupted(connection, error, **_: object) -> None:
                logger.warning("Control MQTT interrupted: %s", type(error).__name__)

            def resumed(connection, return_code, session_present, **_: object) -> None:
                if return_code != mqtt.ConnectReturnCode.ACCEPTED:
                    logger.error("Control MQTT resume was rejected")
                    return
                logger.info("Control MQTT resumed")
                if not session_present:
                    connection.resubscribe_existing_topics()

            connection_options = {
                "endpoint": config.endpoint,
                "client_id": config.client_id,
                "clean_session": False,
                "keep_alive_secs": 30,
                "on_connection_interrupted": interrupted,
                "on_connection_resumed": resumed,
            }
            if config.mqtt_auth == "mtls":
                connection = mqtt_connection_builder.mtls_from_path(
                    cert_filepath=str(config.cert_path),
                    pri_key_filepath=str(config.private_key_path),
                    ca_filepath=str(config.root_ca_path),
                    **connection_options,
                )
            else:
                from awscrt.auth import AwsCredentialsProvider

                credentials_provider = AwsCredentialsProvider.new_default_chain()
                connection = mqtt_connection_builder.websockets_with_default_aws_signing(
                    region=config.region,
                    credentials_provider=credentials_provider,
                    **connection_options,
                )
            connection.connect().result(timeout=15)

            def received(topic: str, payload: bytes, **_: object) -> None:
                if topic == config.control_topic:
                    sink(payload)

            subscribe_future, _ = connection.subscribe(
                topic=config.control_topic,
                qos=mqtt.QoS.AT_LEAST_ONCE,
                callback=received,
            )
            subscribe_future.result(timeout=15)
            logger.info("Subscribed to control topic %s", config.control_topic)
            stop_event.wait()
        except Exception as exc:
            logger.warning("Control subscriber failed: %s", type(exc).__name__)
            stop_event.wait(5)
        finally:
            if connection is not None:
                try:
                    connection.disconnect().result(timeout=3)
                except Exception:
                    pass
