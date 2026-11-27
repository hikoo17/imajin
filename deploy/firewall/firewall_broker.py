"""Socket-activated broker for a fixed allowlist of inbound IPv4 firewall rules."""

from __future__ import annotations

import base64
import http.client
import json
import os
import re
import shlex
import socket
import ssl
import stat
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
from urllib.parse import urlencode


CONFIG_PATH = "/etc/vistra-firewall/config.json"
ROUTER_CA_PATH = "/etc/vistra-firewall/router-ca.pem"
LOCK_DIRECTORY = "/run/vistra-firewall"
MAX_REQUEST_BYTES = 1024
MAX_ROUTER_BYTES = 262_144
MAX_RULES = 32
UFW_WRITE_TIMEOUT = 8
PROTECTED_PORTS = {
    "vps": {21, 22, 23, 80, 443, 3306, 8000, 8642},
    "mikrotik": {21, 22, 23, 80, 443, 8291, 8728, 8729},
}
ROUTER_FILTER_PATH = "/rest/ip/firewall/filter"
ROUTER_FIELDS = ".id,comment,chain,action,protocol,dst-port,src-address,disabled,dynamic,invalid"


class ControlError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PortRule:
    protocol: str
    port: int
    source: IPv4Network

    @property
    def profile(self) -> str:
        return f"Vistra-{self.protocol}-{self.port}"

    @property
    def comment(self) -> str:
        return f"vistra-port-{self.protocol}-{self.port}"

    def response(self, state: str) -> dict:
        return {"protocol": self.protocol, "port": self.port, "source": str(self.source), "state": state}


@dataclass(frozen=True)
class RuleStatus:
    state: str
    router_id: str | None = None


def _valid_port(value: object) -> bool:
    return type(value) is int and 1 <= value <= 65535


def _read_config() -> dict:
    fd = os.open(CONFIG_PATH, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
            raise ValueError("Expected a private, root-owned configuration file")
        contents = file.read(32_769)
    if len(contents) > 32_768:
        raise ValueError("Configuration is too large")
    config = json.loads(contents)
    if not isinstance(config, dict) or set(config) - PROTECTED_PORTS.keys():
        raise ValueError("Invalid target configuration")
    return config


def _rules(items: object, protected: set[int]) -> list[PortRule]:
    if not isinstance(items, list) or len(items) > MAX_RULES:
        raise ValueError("Invalid rule list")
    rules = []
    seen = set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {"protocol", "port", "source"}:
            raise ValueError("Invalid rule fields")
        protocol, port, source = item["protocol"], item["port"], item["source"]
        if protocol not in ("tcp", "udp") or not _valid_port(port) or port in protected:
            raise ValueError("A port is invalid or protected")
        if not isinstance(source, str):
            raise ValueError("Source must be an IPv4 network")
        network = IPv4Network(source)
        if network.prefixlen == 0 or (protocol, port) in seen:
            raise ValueError("Unrestricted sources and duplicate rules are not allowed")
        seen.add((protocol, port))
        rules.append(PortRule(protocol, port, network))
    return sorted(rules, key=lambda rule: (rule.port, rule.protocol))


def _run(command: str, *args: str, timeout: int = 3) -> str:
    try:
        result = subprocess.run(
            [command, *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
            check=True,
            env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"},
        )
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        raise ControlError("unavailable", f"{command} command failed") from exc
    return result.stdout


def _live_ufw_rule_matches(line: str, rule: PortRule) -> bool:
    """Require an exact, active rule belonging to our reserved UFW app profile."""
    app_tag = f"dapp_{rule.profile}"
    try:
        parts = shlex.split(line)
        if parts[:2] != ["-A", "ufw-user-input"] or len(parts) % 2:
            return False
        options = []
        for key, value in zip(parts[2::2], parts[3::2]):
            if key == "-s":
                value = str(IPv4Network(value))
            elif key == "--comment" and value in (f"'{app_tag}'", rf"\'{app_tag}\'"):
                # UFW's direct append can pass literal quotes; restore removes them.
                value = app_tag
            options.append((key, value))
    except ValueError:
        return False
    return Counter(options) == Counter({
        ("-s", str(rule.source)): 1,
        ("-p", rule.protocol): 1,
        ("-m", rule.protocol): 1,
        ("--dport", str(rule.port)): 1,
        ("-m", "comment"): 1,
        ("--comment", app_tag): 1,
        ("-j", "ACCEPT"): 1,
    })


class Ufw:
    @staticmethod
    def read(rules: list[PortRule]) -> dict[PortRule, RuleStatus]:
        saved = _run("/usr/sbin/ufw", "status", "verbose").splitlines()
        if not saved or saved[0] != "Status: active" or not any(
            line.startswith(("Default: deny (incoming),", "Default: reject (incoming),"))
            for line in saved
        ):
            raise ControlError("unavailable", "UFW must be active with incoming deny or reject")
        live = _run("/usr/sbin/iptables", "-w", "2", "-S", "ufw-user-input").splitlines()
        states = {}
        for rule in rules:
            marker = re.compile(rf"(?<![\w-])(?:{rule.profile}|{rule.comment})(?![\w-])", re.I)
            saved_matches = [line.split() for line in saved if marker.search(line)]
            kernel_marker = re.compile(rf"\b[ds]app_{rule.profile}(?![\w-])", re.I)
            live_matches = [line for line in live if kernel_marker.search(line)]
            source = str(rule.source.network_address) if rule.source.prefixlen == 32 else str(rule.source)
            expected = [f"{rule.port}/{rule.protocol}", f"({rule.profile})", "ALLOW", "IN", source, "#", rule.comment]
            state = "unavailable"
            if not saved_matches and not live_matches:
                state = "closed"
            elif saved_matches == [expected] and len(live_matches) == 1 and _live_ufw_rule_matches(live_matches[0], rule):
                state = "open"
            states[rule] = RuleStatus(state)
        return states

    @staticmethod
    def apply(rule: PortRule, _current: RuleStatus, state: str) -> None:
        args = ("allow", "in", "from", str(rule.source), "to", "any", "app", rule.profile, "comment", rule.comment)
        if state == "open":
            info = _run("/usr/sbin/ufw", "app", "info", rule.profile)
            lines = [line.strip() for line in info.splitlines() if line.strip()]
            if lines[:1] != [f"Profile: {rule.profile}"] or lines[-2:] != ["Port:", f"{rule.port}/{rule.protocol}"]:
                raise ControlError("conflict", "UFW application profile does not match its approved port")
            _run("/usr/sbin/ufw", *args, timeout=UFW_WRITE_TIMEOUT)
        else:
            # Match the full profile rule, never a mutable UFW rule number.
            _run("/usr/sbin/ufw", "delete", *args, timeout=UFW_WRITE_TIMEOUT)


class RouterOs:
    def __init__(self, host: IPv4Address, port: int, username: str, password: str) -> None:
        self.host = str(host)
        self.port = port
        self.authorization = "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode("ascii")

    def _request(self, method: str, path: str, body: dict | None = None) -> object:
        try:
            context = ssl.create_default_context(cafile=ROUTER_CA_PATH)
            connection = http.client.HTTPSConnection(self.host, self.port, timeout=4, context=context)
            try:
                connection.request(method, path, json.dumps(body) if body is not None else None, {
                    "Authorization": self.authorization,
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                })
                response = connection.getresponse()
                if response.status != 200:
                    raise ControlError("unavailable", f"RouterOS responded with HTTP {response.status}")
                contents = response.read(MAX_ROUTER_BYTES + 1)
                if len(contents) > MAX_ROUTER_BYTES:
                    raise ValueError("RouterOS response is too large")
                return json.loads(contents)
            finally:
                connection.close()
        except (OSError, http.client.HTTPException, ValueError, RecursionError) as exc:
            raise ControlError("unavailable", "RouterOS TLS connection or response failed") from exc

    def read(self, rules: list[PortRule]) -> dict[PortRule, RuleStatus]:
        records = self._request("GET", ROUTER_FILTER_PATH + "?" + urlencode({".proplist": ROUTER_FIELDS}))
        if not isinstance(records, list) or any(not isinstance(row, dict) for row in records):
            raise ControlError("unavailable", "Invalid RouterOS firewall inventory")
        states = {}
        for rule in rules:
            matches = [row for row in records if row.get("comment") == rule.comment]
            states[rule] = self._status(rule, matches[0]) if len(matches) == 1 else RuleStatus("unavailable")
        return states

    @staticmethod
    def _status(rule: PortRule, record: dict) -> RuleStatus:
        identifier = record.get(".id")
        expected = {"chain": "input", "action": "accept", "protocol": rule.protocol, "dst-port": str(rule.port)}
        source = record.get("src-address")
        disabled = record.get("disabled")
        if (
            not isinstance(identifier, str)
            or not re.fullmatch(r"\*[0-9A-Fa-f]{1,16}", identifier)
            or any(record.get(key) != value for key, value in expected.items())
            or record.get("dynamic", "false") != "false"
            or record.get("invalid", "false") != "false"
            or not isinstance(source, str)
            or disabled not in ("true", "false")
        ):
            return RuleStatus("unavailable")
        try:
            if IPv4Network(source) != rule.source:
                return RuleStatus("unavailable")
        except ValueError:
            return RuleStatus("unavailable")
        return RuleStatus("closed" if disabled == "true" else "open", identifier)

    def apply(self, _rule: PortRule, current: RuleStatus, state: str) -> None:
        self._request("PATCH", f"{ROUTER_FILTER_PATH}/{current.router_id}", {
            "disabled": "false" if state == "open" else "true",
        })


def _target(target: str, config: dict) -> tuple[Ufw | RouterOs | None, list[PortRule]]:
    if target == "vps":
        return Ufw(), _rules(config.get(target, []), PROTECTED_PORTS[target])
    if target not in config:
        return None, []
    router = config[target]
    if not isinstance(router, dict) or set(router) != {"host", "port", "username", "password", "rules"}:
        raise ValueError("Invalid MikroTik settings")
    host, port, username, password = router["host"], router["port"], router["username"], router["password"]
    if not isinstance(host, str) or not _valid_port(port):
        raise ValueError("Invalid RouterOS management endpoint")
    address = IPv4Address(host)
    if not address.is_private or address.is_unspecified or address.is_loopback or address.is_link_local:
        raise ValueError("RouterOS requires a private IPv4 management address")
    if (
        not isinstance(username, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{3,48}", username)
        or username.lower() == "admin"
        or not isinstance(password, str)
        or not 1 <= len(password) <= 256
        or password.startswith("replace_with_")
    ):
        raise ValueError("Invalid dedicated RouterOS credentials")
    return RouterOs(address, port, username, password), _rules(router["rules"], PROTECTED_PORTS[target] | {port})


def _parse_request(request: object) -> str:
    if not isinstance(request, dict) or request.get("target") not in ("vps", "mikrotik"):
        raise ControlError("invalid", "Invalid control target")
    if request.get("op") == "list" and set(request) == {"target", "op"}:
        return request["target"]
    if (
        request.get("op") == "set"
        and set(request) == {"target", "op", "protocol", "port", "state"}
        and request["protocol"] in ("tcp", "udp")
        and _valid_port(request["port"])
        and request["state"] in ("open", "closed")
    ):
        return request["target"]
    raise ControlError("invalid", "Invalid control operation")


def handle_request(request: dict, config: dict) -> dict:
    target = _parse_request(request)
    adapter, rules = _target(target, config)
    if request["op"] == "list":
        if not adapter or not rules:
            return {"configured": False, "rules": []}
        snapshots = adapter.read(rules)
        return {"configured": True, "rules": [rule.response(snapshots[rule].state) for rule in rules]}
    if not adapter or not rules:
        raise ControlError("not_configured", "Target has no allowlisted rules")
    rule = next((rule for rule in rules if (rule.protocol, rule.port) == (request["protocol"], request["port"])), None)
    if rule is None:
        raise ControlError("not_found", "Port is not in the allowlist")
    state = request["state"]
    current = adapter.read([rule])[rule]
    if current.state == "unavailable":
        raise ControlError("conflict", "Managed rule is missing or does not match the allowlist")
    if current.state != state:
        adapter.apply(rule, current, state)
        verified = adapter.read([rule])[rule]
        if verified.state != state or verified.router_id != current.router_id:
            raise ControlError("unavailable", "Managed rule did not reach the requested state")
    return rule.response(state)


def _serve(client: socket.socket) -> None:
    import fcntl

    client.settimeout(2)
    try:
        with client.makefile("rb") as stream:
            line = stream.readline(MAX_REQUEST_BYTES + 1)
        if not line.endswith(b"\n") or len(line) > MAX_REQUEST_BYTES:
            raise ControlError("invalid", "Incomplete or oversized request")
        request = json.loads(line)
        target = _parse_request(request)
        # One systemd instance per connection. No overlapping reads/writes on a target.
        with open(f"{LOCK_DIRECTORY}/{target}.lock", "a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ControlError("busy", "Target already has a pending request") from exc
            reply = handle_request(request, _read_config())
    except ControlError as exc:
        print(f"Firewall broker: {exc.code}: {exc}", file=sys.stderr)
        reply = {"error": exc.code}
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Firewall broker: invalid request or unreadable configuration ({type(exc).__name__})", file=sys.stderr)
        reply = {"error": "unavailable"}
    try:
        client.sendall(json.dumps(reply).encode("ascii") + b"\n")
    except OSError:
        # A disconnected caller must re-read the rule before retrying.
        pass


if __name__ == "__main__":
    with socket.socket(fileno=0) as connection:  # systemd StandardInput=socket
        _serve(connection)
