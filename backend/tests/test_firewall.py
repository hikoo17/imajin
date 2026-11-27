from __future__ import annotations

import io
import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from tests.test_auth import api_client, login_admin

from main import app
from schemas.firewall import VpsListener, VpsListenerList
from services.firewall import FirewallControlError, FirewallService
from services.vps_listeners import VpsListenersUnavailable


PORT = {"protocol": "tcp", "port": 8443, "source": "192.0.2.10/32", "state": "closed"}
ROUTE = "/api/admin/ports"
LISTENERS_ROUTE = f"{ROUTE}/vps/listeners"


class FirewallApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_firewall_routes_require_admin(self) -> None:
        async with api_client() as client:
            with (
                patch.object(app.state, "firewall", Mock()) as service,
                patch("routes.firewall.list_vps_listeners") as listeners,
            ):
                headers = {"Origin": app.state.settings.frontend_origins[0]}
                self.assertEqual((await client.get(f"{ROUTE}/vps")).status_code, 401)
                self.assertEqual((await client.get(LISTENERS_ROUTE)).status_code, 401)
                self.assertEqual((await client.patch(
                    f"{ROUTE}/vps/tcp/8443", headers=headers, json={"state": "open"},
                )).status_code, 401)
                login = await client.post(
                    "/api/auth/login", json={"username": "pegawai", "password": "employee-test-password"},
                )
                self.assertEqual(login.status_code, 200)
                self.assertEqual((await client.get(f"{ROUTE}/mikrotik")).status_code, 403)
                self.assertEqual((await client.get(LISTENERS_ROUTE)).status_code, 403)
                self.assertEqual((await client.patch(
                    f"{ROUTE}/mikrotik/tcp/8443", headers=headers, json={"state": "open"},
                )).status_code, 403)
                self.assertEqual(service.mock_calls, [])
                listeners.assert_not_called()

    async def test_admin_reads_vps_listeners_without_the_broker(self) -> None:
        inventory = VpsListenerList(
            ports=[VpsListener(protocol="tcp", port=443, scope="network")], truncated=False,
        )
        async with api_client() as client:
            await login_admin(client)
            with (
                patch.object(app.state, "firewall", Mock()) as service,
                patch("routes.firewall.list_vps_listeners", return_value=inventory) as listeners,
            ):
                response = await client.get(LISTENERS_ROUTE)
            listeners.assert_called_once_with()
            self.assertEqual(service.mock_calls, [])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.assertEqual(response.json(), {
            "ports": [{"protocol": "tcp", "port": 443, "scope": "network"}],
            "truncated": False,
        })

    async def test_unreadable_listener_inventory_is_not_reported_as_empty(self) -> None:
        async with api_client() as client:
            await login_admin(client)
            with patch("routes.firewall.list_vps_listeners", side_effect=VpsListenersUnavailable):
                response = await client.get(LISTENERS_ROUTE)
        self.assertEqual(response.status_code, 503)

    async def test_disabled_control_does_not_contact_broker(self) -> None:
        async with api_client() as client:
            await login_admin(client)
            with patch.object(app.state, "firewall", FirewallService(None)):
                listing = await client.get(f"{ROUTE}/vps")
                mutation = await client.patch(
                    f"{ROUTE}/vps/tcp/8443", json={"state": "open"},
                    headers={"Origin": app.state.settings.frontend_origins[0]},
                )
            self.assertEqual(listing.status_code, 200)
            self.assertEqual(listing.json(), {"configured": False, "rules": [], "inventory": None})
            self.assertEqual(listing.headers["cache-control"], "private, no-store")
            self.assertEqual(mutation.status_code, 503)

    async def test_admin_gets_rule_and_verified_mutation(self) -> None:
        service = Mock()
        inventory = [{"protocol": "udp", "ports": "67,68", "source": None}]
        service.list_ports.return_value = {"configured": True, "rules": [PORT], "inventory": inventory}
        service.set_port.return_value = {**PORT, "state": "open"}
        async with api_client() as client:
            await login_admin(client)
            with patch.object(app.state, "firewall", service):
                listing = await client.get(f"{ROUTE}/mikrotik")
                with self.assertLogs("routes.firewall", "INFO") as audit:
                    changed = await client.patch(
                        f"{ROUTE}/mikrotik/tcp/8443", json={"state": "open"},
                        headers={"Origin": app.state.settings.frontend_origins[0]},
                    )
        self.assertEqual(listing.json(), {
            "configured": True, "rules": [{**PORT, "interface": None}], "inventory": inventory,
        })
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(changed.json(), {**PORT, "state": "open", "interface": None})
        service.list_ports.assert_called_once_with("mikrotik")
        service.set_port.assert_called_once_with("mikrotik", "tcp", 8443, "open")
        self.assertIn("Firewall state verified actor=", audit.output[-1])

    async def test_bad_origin_and_malformed_requests_never_reach_broker(self) -> None:
        good_url = f"{ROUTE}/vps/tcp/8443"
        payload = {"state": "open"}
        async with api_client() as client:
            await login_admin(client)
            with patch.object(app.state, "firewall", Mock()) as service:
                for headers in ({}, {"Origin": "https://untrusted.example"}):
                    denied = await client.patch(good_url, headers=headers, json=payload)
                    self.assertEqual(denied.status_code, 403)
                allowed = {"Origin": app.state.settings.frontend_origins[0]}
                for url, body in (
                    (good_url, {**payload, "source": "0.0.0.0/0"}),
                    (good_url, {**payload, "interface": "eth0"}),
                    (good_url, {"state": True}),
                    (f"{ROUTE}/vps/tcp/65536", payload),
                    (f"{ROUTE}/vps/sctp/8443", payload),
                    (f"{ROUTE}/other/tcp/8443", payload),
                ):
                    response = await client.patch(url, headers=allowed, json=body)
                    self.assertEqual(response.status_code, 422)
                self.assertEqual(service.mock_calls, [])

    async def test_unlisted_drifted_or_unavailable_rules_report_errors(self) -> None:
        async with api_client() as client:
            await login_admin(client)
            with patch.object(app.state, "firewall", Mock()) as service:
                for code, status in (("not_found", 404), ("conflict", 409), ("unavailable", 503)):
                    service.set_port.side_effect = FirewallControlError(code)
                    response = await client.patch(
                        f"{ROUTE}/vps/tcp/8443", json={"state": "open"},
                        headers={"Origin": app.state.settings.frontend_origins[0]},
                    )
                    self.assertEqual(response.status_code, status)


class FirewallServiceTests(unittest.TestCase):
    def test_only_typed_rule_fields_are_sent_to_local_socket(self) -> None:
        transport = MagicMock()
        socket_path = Path("control.sock")
        transport.__enter__.return_value = transport
        transport.makefile.return_value.__enter__.return_value = io.BytesIO(
            json.dumps(PORT).encode() + b"\n",
        )
        with (
            patch("services.firewall.socket.AF_UNIX", create=True),
            patch("services.firewall.socket.socket", return_value=transport),
        ):
            rule = FirewallService(socket_path).set_port("vps", "tcp", 8443, "closed")
        self.assertEqual(rule.state, "closed")
        transport.connect.assert_called_once_with(str(socket_path))
        self.assertEqual(json.loads(transport.sendall.call_args.args[0]), {
            "target": "vps", "op": "set", "protocol": "tcp", "port": 8443, "state": "closed",
        })

    def test_transport_errors_and_inconsistent_success_are_not_reported_as_success(self) -> None:
        service = FirewallService(Path("control.sock"))
        with (
            patch("services.firewall.socket.AF_UNIX", create=True),
            patch("services.firewall.socket.socket", side_effect=OSError),
        ):
            with self.assertRaisesRegex(FirewallControlError, "unavailable"):
                service.list_ports("vps")
        with patch.object(service, "_request", return_value=PORT):
            with self.assertRaisesRegex(FirewallControlError, "unavailable"):
                service.set_port("vps", "tcp", 8443, "open")
