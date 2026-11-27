from __future__ import annotations

import sys
import unittest
from ipaddress import ip_address
from pathlib import Path
from tempfile import TemporaryDirectory

from schemas.firewall import MAX_VPS_LISTENERS
from services.vps_listeners import VpsListenersUnavailable, list_vps_listeners


def endpoint(address: str, port: int) -> str:
    packed = ip_address(address).packed
    words = (packed[i:i + 4] for i in range(0, len(packed), 4))
    return "".join(f"{int.from_bytes(word, sys.byteorder):08X}" for word in words) + f":{port:04X}"


def row(address: str, port: int, state: str, *, remote: tuple[str, int] | None = None) -> str:
    remote = remote or ("::" if ":" in address else "0.0.0.0", 0)
    return f"  0: {endpoint(address, port)} {endpoint(*remote)} {state} 00000000:00000000\n"


class VpsListenerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.proc_net = Path(self.enterContext(TemporaryDirectory()))
        for name in ("tcp", "udp"):
            self.write_table(name)

    def write_table(self, name: str, *rows: str) -> None:
        (self.proc_net / name).write_text("sl local_address rem_address st tx_queue\n" + "".join(rows), encoding="ascii")

    def test_groups_dual_stack_ports_and_separates_loopback_and_network(self) -> None:
        self.write_table("tcp", row("0.0.0.0", 443, "0A"), row("127.0.0.1", 8000, "0A"))
        self.write_table(
            "tcp6", row("::", 443, "0A"), row("::1", 8000, "0A"),
            row("::ffff:127.0.0.2", 8001, "0A"), row("2001:db8::1", 8002, "0A"),
        )
        self.write_table("udp", row("0.0.0.0", 443, "07"), row("127.0.0.53", 53, "07"))
        self.write_table("udp6", row("::", 53, "07"))

        result = list_vps_listeners(self.proc_net)
        self.assertEqual([(p.protocol, p.port, p.scope) for p in result.ports], [
            ("udp", 53, "network"), ("tcp", 443, "network"), ("udp", 443, "network"),
            ("tcp", 8002, "network"), ("tcp", 8000, "loopback"), ("tcp", 8001, "loopback"),
        ])
        self.assertFalse(result.truncated)

    def test_ignores_tcp_connections_and_connected_udp_without_requiring_ipv6(self) -> None:
        self.write_table("tcp", row("127.0.0.1", 80, "01", remote=("192.0.2.1", 50000)))
        self.write_table(
            "udp", row("127.0.0.1", 8888, "01", remote=("192.0.2.1", 53)),
            row("127.0.0.1", 8889, "07", remote=("192.0.2.1", 53)),
            row("0.0.0.0", 0, "07"),
        )
        self.assertEqual(list_vps_listeners(self.proc_net).ports, [])

    def test_limits_output_and_prioritizes_network_listeners(self) -> None:
        self.write_table("tcp", *(row("127.0.0.1", port, "0A") for port in range(1000, 1000 + MAX_VPS_LISTENERS)))
        self.write_table("udp", row("0.0.0.0", 51820, "07"))

        result = list_vps_listeners(self.proc_net)
        self.assertTrue(result.truncated)
        self.assertEqual(len(result.ports), MAX_VPS_LISTENERS)
        self.assertEqual(result.ports[0].port, 51820)

    def test_reports_read_or_parse_failure_instead_of_empty_inventory(self) -> None:
        self.write_table("tcp6", " 0: invalid 00000000000000000000000000000000:0000 0A\n")
        with self.assertRaises(VpsListenersUnavailable):
            list_vps_listeners(self.proc_net)
        (self.proc_net / "tcp6").unlink()
        (self.proc_net / "udp").unlink()
        with self.assertRaises(VpsListenersUnavailable):
            list_vps_listeners(self.proc_net)
