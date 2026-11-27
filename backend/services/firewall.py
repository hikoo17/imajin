"""Unprivileged client for the local, allowlisted firewall broker."""

from __future__ import annotations

import json
import socket
from pathlib import Path

from pydantic import ValidationError

from schemas.firewall import (
    DesiredPortState,
    FirewallPort,
    FirewallPortList,
    FirewallTarget,
    PortProtocol,
)


MAX_RESPONSE_BYTES = 16_384
BROKER_TIMEOUT_SECONDS = 29
BROKER_ERRORS = ("not_configured", "not_found", "conflict", "busy", "unavailable")


class FirewallControlError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class FirewallService:
    def __init__(self, socket_path: Path | None) -> None:
        self._socket_path = socket_path

    def _request(self, payload: dict) -> dict:
        if self._socket_path is None:
            raise FirewallControlError("not_configured")
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
                client.settimeout(BROKER_TIMEOUT_SECONDS)
                client.connect(str(self._socket_path))
                client.sendall(json.dumps(payload).encode("ascii") + b"\n")
                with client.makefile("rb") as stream:
                    line = stream.readline(MAX_RESPONSE_BYTES + 1)
            if len(line) > MAX_RESPONSE_BYTES or not line.endswith(b"\n"):
                raise ValueError("Incomplete firewall broker response")
            response = json.loads(line)
            if not isinstance(response, dict):
                raise ValueError("Invalid firewall broker response")
        except (AttributeError, OSError, ValueError) as exc:
            raise FirewallControlError("unavailable") from exc

        if "error" in response:
            code = response["error"]
            raise FirewallControlError(code if code in BROKER_ERRORS else "unavailable")
        return response

    def list_ports(self, target: FirewallTarget) -> FirewallPortList:
        if self._socket_path is None:
            return FirewallPortList(configured=False, rules=[])
        try:
            return FirewallPortList.model_validate(self._request({"target": target, "op": "list"}))
        except ValidationError as exc:
            raise FirewallControlError("unavailable") from exc

    def set_port(
        self, target: FirewallTarget, protocol: PortProtocol, port: int, state: DesiredPortState
    ) -> FirewallPort:
        try:
            rule = FirewallPort.model_validate(self._request({
                "target": target, "op": "set", "protocol": protocol, "port": port, "state": state,
            }))
        except ValidationError as exc:
            raise FirewallControlError("unavailable") from exc
        if (rule.protocol, rule.port, rule.state) != (protocol, port, state):
            raise FirewallControlError("unavailable")
        return rule
