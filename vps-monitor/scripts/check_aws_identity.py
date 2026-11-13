"""Print the active AWS caller identity without exposing credentials."""

from __future__ import annotations

import json

import boto3


def main() -> int:
    identity = boto3.client("sts").get_caller_identity()
    print(
        json.dumps(
            {
                "Account": identity.get("Account"),
                "Arn": identity.get("Arn"),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
