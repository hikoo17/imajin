from __future__ import annotations

import json
import unittest
from ipaddress import IPv4Address, IPv4Network
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from firewall_broker import (
    ControlError,
    PortRule,
    ROUTER_CA_PATH,
    ROUTER_FILTER_PATH,
    ROUTER_INVENTORY_COMMAND,
    RouterOs,
    handle_request,
)


VPS_RULE = {"port": 8443, "protocol": "tcp", "source": "192.0.2.10/32"}
ROUTER_RULE = {"port": 51821, "protocol": "udp", "source": "192.0.2.0/24"}
VPS_INVENTORY = [{"protocol": "tcp", "ports": "8443", "source": "192.0.2.99/32"}]
SSH_CONFIG = {"mikrotik_inventory": {"host": "10.11.200.2", "port": 22, "username": "vistra-monitor"}}
CONFIG = {
    "vps": [VPS_RULE],
    "mikrotik": {
        "host": "10.11.200.2", "port": 443, "username": "vistra-ports", "password": "test-password",
        "rules": [ROUTER_RULE],
    },
}


def set_request(target: str, rule: dict, state: str) -> dict:
    return {"target": target, "op": "set", "protocol": rule["protocol"], "port": rule["port"], "state": state}


class FakeUfw:
    def __init__(self):
        self.open = False
        self.applies = []
        self.extra_saved = ""
        self.extra_live = ""
        self.kernel_only = False
        self.live_app_comment = r'"\'dapp_Vistra-tcp-8443\'"'
        self.interface = ""
        self.profile_port = "8443/tcp"
        self.policy = "deny"

    def run(self, command: str, *args: str, timeout: int = 3) -> str:
        if (command, *args) == ("/usr/sbin/iptables", "-w", "2", "-S", "ufw-user-input"):
            ordinary = "-A ufw-user-input -s 192.0.2.99/32 -p tcp -m tcp --dport 8443 -j ACCEPT\n"
            interface = f"-i {self.interface} " if self.interface else ""
            tagged = (f'-A ufw-user-input -s 192.0.2.10/32 {interface}-p tcp -m tcp --dport 8443 '
                       f'-m comment --comment {self.live_app_comment} -j ACCEPT\n')
            return "-N ufw-user-input\n" + ordinary + (tagged if self.open or self.kernel_only else "") + self.extra_live
        if command != "/usr/sbin/ufw":
            raise AssertionError(command)
        if args == ("status", "verbose"):
            interface = f" on {self.interface}" if self.interface else ""
            saved = f"8443/tcp (Vistra-tcp-8443){interface} ALLOW IN    192.0.2.10  # vistra-port-tcp-8443\n"
            return (
                f"Status: active\nDefault: {self.policy} (incoming), allow (outgoing), disabled (routed)\n"
                + "8443/tcp    ALLOW IN    192.0.2.99\n"
                + (saved if self.open else "") + self.extra_saved
            )
        if args == ("app", "info", "Vistra-tcp-8443"):
            return f"Profile: Vistra-tcp-8443\nTitle: Test\n\nPort:\n  {self.profile_port}\n"
        self.applies.append(args)
        self.open = args[0] == "allow"
        return "Rule updated"


class UfwTests(unittest.TestCase):
    def test_open_and_close_verify_saved_and_live_rules_and_are_idempotent(self):
        ufw = FakeUfw()
        with patch("firewall_broker._run", side_effect=ufw.run):
            self.assertEqual(handle_request({"target": "vps", "op": "list"}, CONFIG), {
                "configured": True, "rules": [{**VPS_RULE, "state": "closed"}], "inventory": VPS_INVENTORY,
            })
            for state in ("open", "open", "closed", "closed"):
                result = handle_request(set_request("vps", VPS_RULE, state), CONFIG)
                self.assertEqual(result, {**VPS_RULE, "state": state})
        fixed_args = ("allow", "in", "from", "192.0.2.10/32", "to", "any", "app",
                      "Vistra-tcp-8443", "comment", "vistra-port-tcp-8443")
        self.assertEqual(ufw.applies, [fixed_args, ("delete", *fixed_args)])

    def test_profile_comment_after_iptables_restore_is_also_recognized(self):
        ufw = FakeUfw()
        ufw.open = True
        ufw.live_app_comment = "dapp_Vistra-tcp-8443"
        with patch("firewall_broker._run", side_effect=ufw.run):
            listing = handle_request({"target": "vps", "op": "list"}, CONFIG)
        self.assertEqual(listing, {
            "configured": True, "rules": [{**VPS_RULE, "state": "open"}], "inventory": VPS_INVENTORY,
        })

    def test_inventory_lists_unmanaged_live_allows_without_duplicate_profiles(self):
        ufw = FakeUfw()
        ufw.extra_live = (
            '-A ufw-user-input -p tcp -m tcp --dport 22 -j ACCEPT\n'
            '-A ufw-user-input -p tcp -m tcp --dport 22 -m comment --comment dapp_OpenSSH -j ACCEPT\n'
            '-A ufw-user-input -p udp -m multiport --dports 67,68,1000:1002 -j ACCEPT\n'
            '-A ufw-user-input -p tcp -m tcp --dport 23 -j DROP\n'
            '-A ufw-user-forward -p tcp -m tcp --dport 12345 -j ACCEPT\n'
            '-A ufw-user-input ! -s 192.0.2.10/32 -p tcp -m tcp --dport 2222 -j ACCEPT\n'
        )
        with patch("firewall_broker._run", side_effect=ufw.run):
            listing = handle_request({"target": "vps", "op": "list"}, {"vps": []})
        self.assertEqual(listing, {"configured": False, "rules": [], "inventory": [
            *VPS_INVENTORY,
            {"protocol": "tcp", "ports": "22", "source": None},
            {"protocol": "udp", "ports": "67,68,1000-1002", "source": None},
        ]})

    def test_uses_the_approved_interface_and_rejects_an_interface_mismatch(self):
        ufw = FakeUfw()
        ufw.interface = "wg0"
        rule = {**VPS_RULE, "interface": "wg0"}
        config = {"vps": [rule]}
        with patch("firewall_broker._run", side_effect=ufw.run):
            self.assertEqual(handle_request(set_request("vps", rule, "open"), config), {**rule, "state": "open"})
            ufw.interface = "eth0"
            with self.assertRaisesRegex(ControlError, "does not match"):
                handle_request(set_request("vps", rule, "closed"), config)
            ufw.interface = "wg0"
            self.assertEqual(handle_request(set_request("vps", rule, "closed"), config), {**rule, "state": "closed"})
        args = ("allow", "in", "on", "wg0", "from", VPS_RULE["source"], "to", "any", "app",
                "Vistra-tcp-8443", "comment", "vistra-port-tcp-8443")
        self.assertEqual(ufw.applies, [args, ("delete", *args)])

    def test_never_adopts_an_unowned_profile_rule_or_live_only_rule(self):
        for saved, kernel in (
            ("8443/tcp (Vistra-tcp-8443) ALLOW IN    192.0.2.10 # manual rule\n", False),
            ("", True),
        ):
            ufw = FakeUfw()
            ufw.extra_saved, ufw.kernel_only = saved, kernel
            with patch("firewall_broker._run", side_effect=ufw.run):
                with self.assertRaisesRegex(ControlError, "does not match"):
                    handle_request(set_request("vps", VPS_RULE, "closed"), CONFIG)
                listing = handle_request({"target": "vps", "op": "list"}, CONFIG)
                self.assertEqual(listing["rules"][0]["state"], "unavailable")
            self.assertEqual(ufw.applies, [])

    def test_wrong_profile_port_and_non_default_deny_block_mutation(self):
        ufw = FakeUfw()
        ufw.profile_port = "8443/tcp|22/tcp"
        with patch("firewall_broker._run", side_effect=ufw.run):
            with self.assertRaisesRegex(ControlError, "profile does not match"):
                handle_request(set_request("vps", VPS_RULE, "open"), CONFIG)
            ufw.policy = "allow"
            with self.assertRaisesRegex(ControlError, "incoming deny or reject"):
                handle_request(set_request("vps", VPS_RULE, "open"), CONFIG)
        self.assertEqual(ufw.applies, [])

    def test_unverified_result_cannot_succeed(self):
        ufw = FakeUfw()

        def failed_update(command, *args, **kwargs):
            result = ufw.run(command, *args, **kwargs)
            ufw.open = False
            return result

        with patch("firewall_broker._run", side_effect=failed_update):
            with self.assertRaisesRegex(ControlError, "did not reach the requested state"):
                handle_request(set_request("vps", VPS_RULE, "open"), CONFIG)


class RouterOsTests(unittest.TestCase):
    def setUp(self):
        self.record = {
            ".id": "*A", "comment": "vistra-port-udp-51821", "chain": "input", "action": "accept",
            "protocol": "udp", "dst-port": "51821", "src-address": "192.0.2.0/24", "disabled": "true",
        }

    def test_only_toggles_disabled_on_the_preapproved_input_rule(self):
        def mock_rest(method, path, body=None):
            if method == "GET":
                url = urlsplit(path)
                self.assertEqual(url.path, ROUTER_FILTER_PATH)
                self.assertIn(".proplist", parse_qs(url.query))
                return [self.record, {**self.record, ".id": "*B", "comment": "different-rule"}]
            self.assertEqual(path, f"{ROUTER_FILTER_PATH}/*A")
            self.record.update(body)
            return self.record

        with patch.object(RouterOs, "_request", side_effect=mock_rest) as rest:
            for state in ("open", "open", "closed", "closed"):
                self.assertEqual(handle_request(set_request("mikrotik", ROUTER_RULE, state), CONFIG), {
                    **ROUTER_RULE, "state": state,
                })
            writes = [call.args[2] for call in rest.call_args_list if call.args[0] == "PATCH"]
        self.assertEqual(writes, [{"disabled": "false"}, {"disabled": "true"}])

    def test_lists_managed_and_unmanaged_rules_from_one_rest_snapshot(self):
        managed = {**self.record, "disabled": "false"}
        ordinary = {**managed, "comment": "VPN", "dst-port": "51820"}
        with patch.object(RouterOs, "_request", return_value=[managed, ordinary]) as rest:
            listing = handle_request({"target": "mikrotik", "op": "list"}, CONFIG)
        self.assertEqual(listing, {
            "configured": True,
            "rules": [{**ROUTER_RULE, "state": "open"}],
            "inventory": [{"protocol": "udp", "ports": "51820", "source": "192.0.2.0/24"}],
        })
        self.assertEqual(rest.call_count, 1)
        self.assertEqual(rest.call_args.args[0], "GET")

    def test_missing_duplicate_or_drifted_rule_is_not_writable(self):
        for rows in ([], [self.record, {**self.record, ".id": "*B"}],
                     [{**self.record, "chain": "forward"}], [{**self.record, "src-address": "0.0.0.0/0"}],
                     [{**self.record, ".id": "../service"}], [{**self.record, "disabled": None}]):
            with patch.object(RouterOs, "_request", return_value=rows) as rest:
                with self.assertRaisesRegex(ControlError, "does not match"):
                    handle_request(set_request("mikrotik", ROUTER_RULE, "open"), CONFIG)
                self.assertEqual(rest.call_count, 1)
                self.assertEqual(rest.call_args.args[0], "GET")

    def test_requires_same_rule_in_requested_state_on_read_back(self):
        for verified in (self.record, {**self.record, ".id": "*B", "disabled": "false"}):
            with self.subTest(rule=verified), patch.object(
                RouterOs, "_request", side_effect=[[self.record], {}, [verified]],
            ) as rest:
                with self.assertRaisesRegex(ControlError, "did not reach the requested state"):
                    handle_request(set_request("mikrotik", ROUTER_RULE, "open"), CONFIG)
                self.assertEqual([call.args[0] for call in rest.call_args_list], ["GET", "PATCH", "GET"])

    def test_tls_is_verified_and_redirects_are_not_followed(self):
        router = RouterOs(IPv4Address("10.11.200.2"), 443, "vistra-ports", "test-password")
        rule = PortRule("udp", 51821, IPv4Network("192.0.2.0/24"))
        with patch("firewall_broker.ssl.create_default_context") as context, patch(
            "firewall_broker.http.client.HTTPSConnection",
        ) as https:
            reply = https.return_value.getresponse.return_value
            reply.status = 200
            reply.read.return_value = json.dumps([self.record]).encode()
            self.assertEqual(router.read([rule])[rule].state, "closed")
            context.assert_called_once_with(cafile=ROUTER_CA_PATH)
            https.assert_called_once_with("10.11.200.2", 443, timeout=4, context=context.return_value)
            reply.status = 302
            with self.assertRaisesRegex(ControlError, "HTTP 302"):
                router.read([rule])
            self.assertEqual(https.return_value.request.call_count, 2)


class RouterInventoryTests(unittest.TestCase):
    def test_reads_only_static_input_allows_via_pinned_ssh(self):
        accept = {"chain": "input", "action": "accept", "protocol": "udp", "dst-port": 51820.0}
        records = [
            accept, {**accept, "dst-port": "67,68"},
            {"chain": "input", "action": "accept", "src-address": "10.11.200.0/24"},
            {**accept, "disabled": True}, {**accept, "dynamic": "true"},
            {**accept, "chain": "forward"}, {**accept, "action": "drop"},
            {**accept, "src-address-list": "private-addresses"},
            {**accept, "dst-port": "70000"},
            {"chain": "input", "action": "accept", "connection-state": "established,related"},
        ]
        with patch.dict("os.environ", {"CREDENTIALS_DIRECTORY": "/credentials"}), patch(
            "firewall_broker._run", return_value=json.dumps(records),
        ) as run:
            listing = handle_request({"target": "mikrotik", "op": "list"}, SSH_CONFIG)
        self.assertEqual(listing, {"configured": False, "rules": [], "inventory": [
            {"protocol": "udp", "ports": "51820", "source": None},
            {"protocol": "udp", "ports": "67,68", "source": None},
            {"protocol": "any", "ports": None, "source": "10.11.200.0/24"},
        ]})
        args = run.call_args.args
        self.assertEqual(args[0], "/usr/bin/ssh")
        self.assertIn("-oStrictHostKeyChecking=yes", args)
        self.assertIn("-oUserKnownHostsFile=/credentials/router-known-hosts", args)
        self.assertEqual(args[-2:], ("vistra-monitor@10.11.200.2", ROUTER_INVENTORY_COMMAND))
        self.assertNotIn(".id", args[-1])

    def test_router_cli_errors_are_not_treated_as_an_empty_inventory(self):
        with patch.dict("os.environ", {"CREDENTIALS_DIRECTORY": "/credentials"}), patch(
            "firewall_broker._run", return_value="input does not match any value of value-name",
        ):
            with self.assertRaisesRegex(ControlError, "Invalid RouterOS SSH inventory response"):
                handle_request({"target": "mikrotik", "op": "list"}, SSH_CONFIG)

    def test_cannot_use_read_only_ssh_for_writes(self):
        with patch("firewall_broker._run") as run:
            with self.assertRaises(ControlError) as raised:
                handle_request(set_request("mikrotik", ROUTER_RULE, "open"), SSH_CONFIG)
        self.assertEqual(raised.exception.code, "not_configured")
        run.assert_not_called()


class AllowlistTests(unittest.TestCase):
    def test_disabled_unknown_or_invalid_request_never_invokes_adapter(self):
        with patch("firewall_broker._run") as run:
            self.assertEqual(handle_request({"target": "vps", "op": "list"}, {}), {"configured": False, "rules": []})
            for request, code in (
                (set_request("vps", {**VPS_RULE, "port": 8444}, "open"), "not_found"),
                (set_request("vps", {**VPS_RULE, "port": True}, "open"), "invalid"),
                ({**set_request("vps", VPS_RULE, "open"), "source": "0.0.0.0/0"}, "invalid"),
            ):
                with self.assertRaises(ControlError) as raised:
                    handle_request(request, CONFIG)
                self.assertEqual(raised.exception.code, code)
        run.assert_not_called()

    def test_config_rejects_management_ports_duplicates_and_unrestricted_sources(self):
        for rules in (
            [{**VPS_RULE, "port": 22}], [{**VPS_RULE, "port": 51820}], [VPS_RULE, VPS_RULE],
            [{**VPS_RULE, "source": "0.0.0.0/0"}], [{**VPS_RULE, "interface": "wg+"}],
        ):
            with patch("firewall_broker._run") as run:
                with self.assertRaises(ValueError):
                    handle_request({"target": "vps", "op": "list"}, {"vps": rules})
                run.assert_not_called()

    def test_config_rejects_a_custom_router_management_port(self):
        config = {"mikrotik": {**CONFIG["mikrotik"], "port": ROUTER_RULE["port"]}}
        with patch.object(RouterOs, "_request") as rest:
            with self.assertRaisesRegex(ValueError, "protected"):
                handle_request({"target": "mikrotik", "op": "list"}, config)
            rest.assert_not_called()
