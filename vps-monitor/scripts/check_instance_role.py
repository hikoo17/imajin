"""Print the attached EC2 instance-role name without exposing credentials."""

from __future__ import annotations

import urllib.error
import urllib.request


def main() -> int:
    try:
        token_request = urllib.request.Request(
            "http://169.254.169.254/latest/api/token",
            method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"},
        )
        token = urllib.request.urlopen(token_request, timeout=2).read().decode()
        role_request = urllib.request.Request(
            "http://169.254.169.254/latest/meta-data/iam/security-credentials/",
            headers={"X-aws-ec2-metadata-token": token},
        )
        role = urllib.request.urlopen(role_request, timeout=2).read().decode().strip()
    except (OSError, urllib.error.URLError):
        print("NO_INSTANCE_ROLE")
        return 1
    print(role or "NO_INSTANCE_ROLE")
    return 0 if role else 1


if __name__ == "__main__":
    raise SystemExit(main())
