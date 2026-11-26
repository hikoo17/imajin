"""CLI entry point for ``python -m security_monitor``."""

from __future__ import annotations

import argparse
import logging
import os

from .config import ConfigError, load_config
from .metrics import (
    MetricsCollectionError,
    collect_vps_observation,
    metrics_snapshot,
    update_metrics_history,
)
from .mikrotik import (
    MikrotikCollectionError,
    collect_routeros_security_logs,
    collect_routeros_snapshot,
    mikrotik_metrics_snapshot,
    update_mikrotik_history,
)
from .publisher import AwsIotPublisher, PublishError
from .monitor import VpsSecurityMonitor, install_signal_handlers


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Monitor VPS and MikroTik security evidence and publish AWS IoT telemetry"
    )
    parser.add_argument(
        "--config",
        default="/etc/vistra-security-monitor/config.json",
        help="Path to the JSON configuration file",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check-config",
        action="store_true",
        help="Validate configuration and exit without reading logs or publishing",
    )
    mode.add_argument(
        "--publish-metrics",
        action="store_true",
        help="Collect one VPS metric sample, publish the retained history, and exit",
    )
    mode.add_argument(
        "--publish-mikrotik",
        action="store_true",
        help="Collect one read-only RouterOS sample, publish it, and exit",
    )
    mode.add_argument(
        "--check-mikrotik-security",
        action="store_true",
        help="Validate the fixed read-only RouterOS security-log query without publishing",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log AWS messages instead of publishing them",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if args.dry_run:
        os.environ["VISTRA_MONITOR_DRY_RUN"] = "true"
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        logging.getLogger(__name__).error("Invalid configuration: %s", exc)
        return 2
    if args.check_config:
        logging.getLogger(__name__).info(
            "Configuration is valid: %d sources, %d parsers, %d detection rules; "
            "MikroTik security %s",
            len(config.sources),
            len(config.rules),
            len(config.detection_rules),
            (
                "enabled"
                if config.mikrotik.enabled and config.mikrotik.security_enabled
                else "disabled"
            ),
        )
        return 0

    if args.publish_metrics:
        try:
            sample, host, filesystems, network_interfaces = collect_vps_observation()
            history = update_metrics_history(
                config.metrics_history_file,
                sample,
                limit=config.metrics_history_limit,
            )
            snapshot = metrics_snapshot(
                history,
                source_id=config.metrics_source_id,
                host=host,
                filesystems=filesystems,
                network_interfaces=network_interfaces,
            )
            AwsIotPublisher(config.aws).publish_metrics(snapshot)
        except (MetricsCollectionError, PublishError) as exc:
            logging.getLogger(__name__).error("Could not publish VPS metrics: %s", exc)
            return 1
        logging.getLogger(__name__).info(
            "Published VPS metrics snapshot with %d samples",
            len(snapshot["samples"]),
        )
        return 0

    if args.check_mikrotik_security:
        if not config.mikrotik.enabled or not config.mikrotik.security_enabled:
            logging.getLogger(__name__).error(
                "MikroTik security collection is disabled"
            )
            return 2
        try:
            records = collect_routeros_security_logs(config.mikrotik)
        except MikrotikCollectionError as exc:
            logging.getLogger(__name__).error(
                "Could not validate MikroTik security collection: %s",
                exc,
            )
            return 1
        logging.getLogger(__name__).info(
            "MikroTik security query is valid; %d currently matching records were read and nothing was published",
            len(records),
        )
        return 0

    if args.publish_mikrotik:
        if not config.mikrotik.enabled:
            logging.getLogger(__name__).error(
                "MikroTik collection is disabled; configure a dedicated read-only identity first"
            )
            return 2
        publisher = AwsIotPublisher(config.aws)
        try:
            sample, device, interfaces, services = collect_routeros_snapshot(
                config.mikrotik
            )
            history = update_mikrotik_history(
                config.mikrotik.history_file,
                sample,
                limit=config.mikrotik.history_limit,
            )
            snapshot = mikrotik_metrics_snapshot(
                history,
                device=device,
                interfaces=interfaces,
                services=services,
            )
            publisher.publish_mikrotik_metrics(snapshot)
        except (MikrotikCollectionError, PublishError) as exc:
            logging.getLogger(__name__).error(
                "Could not publish MikroTik metrics: %s", exc
            )
            return 1
        finally:
            publisher.close()
        logging.getLogger(__name__).info(
            "Published MikroTik snapshot with %d samples and %d interfaces",
            len(snapshot["samples"]),
            len(snapshot["interfaces"]),
        )
        return 0

    monitor = VpsSecurityMonitor(config, AwsIotPublisher(config.aws))
    install_signal_handlers(monitor)
    monitor.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
