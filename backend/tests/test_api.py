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
from services.hermes import HermesModelNotAvailableError


class StubHermesService:
    def __init__(self) -> None:
        self.messages: list[dict[str, str]] = []
        self.approval: dict | None = None
        self.model: str | None = None
        self.provider: str | None = None
        self.force_refresh = False

    async def is_reachable(self) -> bool:
        return True

    async def get_model_catalog(self, *, force_refresh: bool = False) -> dict:
        self.force_refresh = force_refresh
        return {
            "default_model": "hermes-agent",
            "active_provider": "gemini",
            "active_model": "gemini-3.6-flash",
            "providers": [
                {
                    "id": "gemini",
                    "name": "Google AI Studio",
                    "current": True,
                    "free_tier": None,
                    "models": [
                        {
                            "id": "gemini-3.6-flash",
                            "free": False,
                            "reasoning": True,
                            "fast": False,
                            "can_disable_reasoning": False,
                        }
                    ],
                }
            ],
        }

    async def validate_model_selection(self, *, provider=None, model=None) -> None:
        if provider == "missing" or model == "missing":
            raise HermesModelNotAvailableError(
                "The selected Hermes model is no longer available"
            )

    async def create_chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        model=None,
        provider=None,
    ) -> str:
        self.messages = messages
        self.model = model
        self.provider = provider
        return "A VPC is an isolated virtual network."

    async def stream_chat_completion(
        self,
        messages,
        *,
        idempotency_key=None,
        model=None,
        provider=None,
    ):
        self.messages = messages
        self.model = model
        self.provider = provider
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
        self.assertEqual(response.json()["app_name"], "IMAJIN")

    async def test_health_reports_hermes_connectivity(self) -> None:
        async with api_client(StubHermesService()) as client:
            response = await client.get("/api/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "hermes_connected": True})

    async def test_models_returns_authenticated_hermes_catalog(self) -> None:
        stub = StubHermesService()
        async with api_client(stub) as client:
            response = await client.get("/api/models?refresh=true")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(stub.force_refresh)
        self.assertEqual(response.json()["active_provider"], "gemini")
        self.assertEqual(
            response.json()["providers"][0]["models"][0]["id"],
            "gemini-3.6-flash",
        )
        self.assertFalse(response.json()["providers"][0]["models"][0]["free"])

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

    async def test_chat_forwards_selected_provider_and_model(self) -> None:
        stub = StubHermesService()
        async with api_client(stub) as client:
            response = await client.post(
                "/api/chat",
                json={
                    "message": "Use the selected model",
                    "model": "gemini-3.6-flash",
                    "provider": "gemini",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(stub.provider, "gemini")
        self.assertEqual(stub.model, "gemini-3.6-flash")

    async def test_chat_rejects_incomplete_or_unavailable_model_selection(self) -> None:
        stub = StubHermesService()
        async with api_client(stub) as client:
            incomplete = await client.post(
                "/api/chat",
                json={"message": "Hello", "model": "gemini-3.6-flash"},
            )
            unavailable = await client.post(
                "/api/chat",
                json={"message": "Hello", "model": "missing", "provider": "missing"},
            )

        self.assertEqual(incomplete.status_code, 422)
        self.assertEqual(unavailable.status_code, 422)
        self.assertEqual(
            unavailable.json()["detail"],
            "The selected Hermes model is no longer available",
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
                    "model": "gemini-3.6-flash",
                    "provider": "gemini",
                },
            )

        self.assertEqual(response.status_code, 200)
        self.assertIn("event: tool", response.text)
        self.assertIn('"label": "list files"', response.text)
        self.assertIn('"content": "Task complete."', response.text)
        self.assertEqual(stub.messages, [{"role": "user", "content": "List the files"}])
        self.assertEqual(stub.provider, "gemini")
        self.assertEqual(stub.model, "gemini-3.6-flash")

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

    async def test_employee_cannot_access_model_catalog(self) -> None:
        async with api_client(StubHermesService(), role="pegawai") as client:
            response = await client.get("/api/models")

        self.assertEqual(response.status_code, 403)

    async def test_unauthenticated_chat_is_rejected(self) -> None:
        async with api_client(StubHermesService(), role=None) as client:
            response = await client.post("/api/chat", json={"message": "Hello"})

        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
