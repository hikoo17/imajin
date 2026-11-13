from __future__ import annotations

import os
import unittest
from contextlib import asynccontextmanager

import httpx

os.environ["AWS_IOT_ENABLED"] = "false"
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["INITIAL_ADMIN_USERNAME"] = "admin"
os.environ["INITIAL_ADMIN_PASSWORD"] = "admin-test-password"
os.environ["INITIAL_EMPLOYEE_USERNAME"] = "pegawai"
os.environ["INITIAL_EMPLOYEE_PASSWORD"] = "employee-test-password"

from main import app


@asynccontextmanager
async def api_client():
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client


async def login_admin(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "admin-test-password"},
    )
    assert response.status_code == 200


class AuthApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_login_me_and_logout(self) -> None:
        async with api_client() as client:
            unauthorized = await client.get("/api/auth/me")
            await login_admin(client)
            authenticated = await client.get("/api/auth/me")
            logout = await client.post("/api/auth/logout")
            after_logout = await client.get("/api/auth/me")

        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(authenticated.status_code, 200)
        self.assertEqual(authenticated.json()["role"], "admin")
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(after_logout.status_code, 401)

    async def test_invalid_login_uses_generic_error(self) -> None:
        async with api_client() as client:
            response = await client.post(
                "/api/auth/login",
                json={"username": "admin", "password": "wrong-password"},
            )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["detail"], "Invalid username or password")

    async def test_admin_can_create_and_manage_user(self) -> None:
        async with api_client() as client:
            await login_admin(client)
            created = await client.post(
                "/api/admin/users",
                json={
                    "username": "operator",
                    "full_name": "Operator",
                    "password": "operator-password",
                    "role": "pegawai",
                },
            )
            user_id = created.json()["id"]
            updated = await client.patch(
                f"/api/admin/users/{user_id}",
                json={"full_name": "Operator VPS", "is_active": False},
            )
            deleted = await client.delete(f"/api/admin/users/{user_id}")

        self.assertEqual(created.status_code, 201)
        self.assertEqual(updated.status_code, 200)
        self.assertFalse(updated.json()["is_active"])
        self.assertEqual(deleted.status_code, 200)

    async def test_employee_cannot_manage_users(self) -> None:
        async with api_client() as client:
            login = await client.post(
                "/api/auth/login",
                json={"username": "pegawai", "password": "employee-test-password"},
            )
            response = await client.get("/api/admin/users")
            sessions_response = await client.get("/api/admin/sessions")

        self.assertEqual(login.status_code, 200)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(sessions_response.status_code, 403)

    async def test_admin_can_monitor_and_revoke_sessions(self) -> None:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with (
                httpx.AsyncClient(
                    transport=transport,
                    base_url="http://testserver",
                    headers={"User-Agent": "Vistra Admin Browser"},
                ) as admin_client,
                httpx.AsyncClient(
                    transport=transport,
                    base_url="http://testserver",
                    headers={"User-Agent": "Vistra Employee Browser"},
                ) as employee_client,
            ):
                await login_admin(admin_client)
                employee_login = await employee_client.post(
                    "/api/auth/login",
                    json={"username": "pegawai", "password": "employee-test-password"},
                )
                employee_id = employee_login.json()["user"]["id"]

                listed = await admin_client.get("/api/admin/sessions")
                sessions = listed.json()
                admin_session = next(item for item in sessions if item["is_current"])
                employee_session = next(
                    item
                    for item in sessions
                    if item["user_agent"] == "Vistra Employee Browser"
                )

                current_revoke = await admin_client.delete(
                    f"/api/admin/sessions/{admin_session['id']}"
                )
                employee_revoke = await admin_client.delete(
                    f"/api/admin/sessions/{employee_session['id']}"
                )
                employee_after_revoke = await employee_client.get("/api/auth/me")

        self.assertEqual(employee_login.status_code, 200)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(employee_session["user_id"], employee_id)
        self.assertIsNotNone(employee_session["ip_address"])
        self.assertEqual(current_revoke.status_code, 400)
        self.assertEqual(employee_revoke.status_code, 200)
        self.assertEqual(employee_after_revoke.status_code, 401)

    async def test_admin_can_revoke_all_sessions_for_user(self) -> None:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with (
                httpx.AsyncClient(transport=transport, base_url="http://testserver") as admin_client,
                httpx.AsyncClient(transport=transport, base_url="http://testserver") as employee_client,
            ):
                await login_admin(admin_client)
                employee_login = await employee_client.post(
                    "/api/auth/login",
                    json={"username": "pegawai", "password": "employee-test-password"},
                )
                employee_id = employee_login.json()["user"]["id"]
                revoked = await admin_client.delete(
                    f"/api/admin/sessions/users/{employee_id}"
                )
                employee_after_revoke = await employee_client.get("/api/auth/me")

        self.assertEqual(revoked.status_code, 200)
        self.assertGreaterEqual(revoked.json()["revoked"], 1)
        self.assertEqual(employee_after_revoke.status_code, 401)

    async def test_admin_bulk_revoke_keeps_current_session(self) -> None:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with (
                httpx.AsyncClient(transport=transport, base_url="http://testserver") as current_client,
                httpx.AsyncClient(transport=transport, base_url="http://testserver") as other_client,
            ):
                await login_admin(current_client)
                current_user = await current_client.get("/api/auth/me")
                await login_admin(other_client)

                revoked = await current_client.delete(
                    f"/api/admin/sessions/users/{current_user.json()['id']}"
                )
                current_after_revoke = await current_client.get("/api/auth/me")
                other_after_revoke = await other_client.get("/api/auth/me")

        self.assertEqual(revoked.status_code, 200)
        self.assertGreaterEqual(revoked.json()["revoked"], 1)
        self.assertEqual(current_after_revoke.status_code, 200)
        self.assertEqual(other_after_revoke.status_code, 401)


if __name__ == "__main__":
    unittest.main()
