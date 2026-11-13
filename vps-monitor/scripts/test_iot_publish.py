"""Publish one schema-valid NORMAL diagnostic event to the alert topic."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from uuid import uuid4

import boto3


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--topic", default="monitoring/security/alert")
    parser.add_argument("--retain", action="store_true")
    args = parser.parse_args()

    event = {
        "event_id": str(uuid4()),
        "incident_id": None,
        "activity": "NORMAL",
        "area": "VPS-TEST",
        "source": "diagnostic",
        "event_type": "publish_test",
        "severity": "info",
        "message": "Authorized AWS IoT publish diagnostic",
        "source_ip": None,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "action": "STATE",
        "rule_id": None,
        "observed_count": 0,
        "active_incidents": 0,
    }
    client = boto3.client(
        "iot-data",
        region_name=args.region,
        endpoint_url=f"https://{args.endpoint}",
    )
    client.publish(
        topic=args.topic,
        qos=1,
        retain=args.retain,
        payload=json.dumps(event, separators=(",", ":")).encode(),
    )
    print("PUBLISH_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
