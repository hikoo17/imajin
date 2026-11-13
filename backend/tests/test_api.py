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


class StubHermesService:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []
        self.approval: dict | None = None

    async def is_reachable(self) -> bool:
        return True

    async def create_chat_completion(self, messages: list[dict[str, str]]) -> str:
        self.messages = messages
        return "A VPC is an isolated virtual network."

    async def stream_chat_completion(self, messages, *, idempotency_key=None):
        self.messages = messages
        yield {
            "type": "tool",
            "tool": "terminal",
            "label": "list files",
            "status": "running",
            "tool_call_id": "call-1",
        }
        yield {"type": "delta", "content": "Task complete."}
        yield {"type": "finish", "finish_reason": "stop"}
        yield {"type": "done"}

    async def submit_approval(self, **payload) -> None:
        self.approval = payload


@asynccontextmanager
async def api_client(service: StubHermesService | None = None, *, role: str | None = "admin"):
    async with app.router.lifespan_context(app):
        original = app.state.hermes
        if service is not None:
            app.state.hermes = service
        transport = httpx.ASGITransport(app=app)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                if role:
                    credentials = {
                        "admin": ("admin", "admin-test-password"),
                        "pegawai": ("pegawai", "employee-test-password"),
                    }[role]
                    login = await client.post(
                        "/api/auth/login",
                        json={"username": credentials[0], "password": credentials[1]},
                    )
                    assert login.status_code == 200
                yield client
        finally:
            app.state.hermes = original


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_config_contains_only_public_values(self) -> None:
        async with api_client() as client:
            response = await client.get("/api/config")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"app_name", "model", "max_message_length"})
        self.assertEqual(response.json()["app_name"], "TI Junior App")

    async def test_health_reports_hermes_connectivity(self) -> None:
        async with api_client(StubHermesService()) as client:
            response = await client.get("/api/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "hermes_connected": True})

    async def test_chat_forwards_explicit_history(self) -> None:
        stub = StubHermesService()
        async with api_client(stub) as client:
            response = await client.post(
                "/api/chat",
                json={
                    "message": "What does it isolate?",
                    "conversation_id": "local-conversation-1",
                    "history": [
                        {"role": "user", "content": "What is a VPC?"},
                        {"role": "assistant", "content": "A virtual private cloud."},
                    ],
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["conversation_id"], "local-conversation-1")
        self.assertEqual(
            stub.messages,
            [
                {"role": "user", "content": "What is a VPC?"},
                {"role": "assistant", "content": "A virtual private cloud."},
                {"role": "user", "content": "What does it isolate?"},
            ],
        )

    async def test_blank_message_is_rejected(self) -> None:
        async with api_client() as client:
            response = await client.post("/api/chat", json={"message": "   "})

        self.assertEqual(response.status_code, 422)

    async def test_stream_forwards_progress_and_content(self) -> None:
        stub = StubHermesService()
        async with api_client(stub) as client:
            response = await client.post(
                "/api/chat/stream",
                json={
                    "message": "List the files",
                    "conversation_id": "stream-test",
                    "request_id": "request-1",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("event: tool", response.text)
        self.assertIn('"label": "list files"', response.text)
        self.assertIn('"content": "Task complete."', response.text)
        self.assertEqual(stub.messages, [{"role": "user", "content": "List the files"}])

    async def test_approval_is_forwarded(self) -> None:
        stub = StubHermesService()
        async with api_client(stub) as client:
            response = await client.post(
                "/api/chat/approval",
                json={
                    "run_id": "chatcmpl-1",
                    "request_id": "prompt-1",
                    "execution_generation": 2,
                    "choice": "once",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            stub.approval,
            {
                "run_id": "chatcmpl-1",
                "request_id": "prompt-1",
                "execution_generation": 2,
                "choice": "once",
            },
        )

    async def test_employee_cannot_access_chat(self) -> None:
        async with api_client(StubHermesService(), role="pegawai") as client:
            response = await client.post("/api/chat", json={"message": "Hello"})

        self.assertEqual(response.status_code, 403)

    async def test_unauthenticated_chat_is_rejected(self) -> None:
        async with api_client(StubHermesService(), role=None) as client:
            response = await client.post("/api/chat", json={"message": "Hello"})

        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
