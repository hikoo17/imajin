"""Read TCP listeners and unconnected UDP bindings on the local Linux host."""

from __future__ import annotations

import sys
from ipaddress import IPv4Address, IPv6Address
from pathlib import Path

from schemas.firewall import MAX_VPS_LISTENERS, PortProtocol, VpsListener, VpsListenerList


class VpsListenersUnavailable(Exception):
    """The live socket tables could not be read."""


def _unpack_endpoint(value: str, *, ipv6: bool) -> tuple[IPv4Address | IPv6Address, int]:
    address, port = value.split(":")
    if len(address) != (32 if ipv6 else 8) or len(port) != 4:
        raise ValueError("Invalid socket address")
    # Linux prints each native-endian address word as a hex integer.
    packed = b"".join(
        int(address[i:i + 8], 16).to_bytes(4, sys.byteorder) for i in range(0, len(address), 8)
    )
    return (IPv6Address(packed) if ipv6 else IPv4Address(packed)), int(port, 16)


def list_vps_listeners(proc_net: Path = Path("/proc/self/net")) -> VpsListenerList:
    loopback_only: dict[tuple[PortProtocol, int], bool] = {}
    for protocol, state in (("tcp", "0A"), ("udp", "07")):
        for ipv6 in (False, True):
            path = proc_net / (f"{protocol}6" if ipv6 else protocol)
            zero_endpoint = "0" * (32 if ipv6 else 8) + ":0000"
            try:
                table = path.open(encoding="ascii")
            except FileNotFoundError as exc:
                if ipv6:
                    continue  # IPv6 may be disabled on the host.
                raise VpsListenersUnavailable from exc
            except OSError as exc:
                raise VpsListenersUnavailable from exc

            try:
                with table:
                    next(table)  # Column headings
                    for line in table:
                        _, local, remote, found_state, *_ = line.split(maxsplit=4)
                        if found_state != state or (protocol == "udp" and remote != zero_endpoint):
                            continue
                        address, port = _unpack_endpoint(local, ipv6=ipv6)
                        if not 1 <= port <= 65535:
                            continue
                        if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
                            address = address.ipv4_mapped
                        key = (protocol, port)
                        loopback_only[key] = loopback_only.get(key, True) and address.is_loopback
            except (OSError, ValueError, StopIteration, OverflowError) as exc:
                raise VpsListenersUnavailable from exc

    rows = sorted(loopback_only.items(), key=lambda row: (row[1], row[0][1], row[0][0]))
    return VpsListenerList(
        ports=[
            VpsListener(protocol=protocol, port=port, scope="loopback" if local else "network")
            for (protocol, port), local in rows[:MAX_VPS_LISTENERS]
        ],
        truncated=len(rows) > MAX_VPS_LISTENERS,
    )
