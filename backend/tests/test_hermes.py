from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

import httpx

from services.hermes import (
    HermesInvalidResponseError,
    HermesModelNotAvailableError,
    HermesService,
)


def settings(*, free_provider: str = "", model: str = "hermes-agent") -> SimpleNamespace:
    return SimpleNamespace(
        hermes_connect_timeout=2.0,
        hermes_request_timeout=10.0,
        hermes_configured=True,
        hermes_api_key="test-key",
        hermes_model=model,
        hermes_free_provider=free_provider,
        model_options_url="http://hermes/api/model/options",
        chat_completions_url="http://hermes/v1/chat/completions",
    )


class HermesModelCatalogTests(unittest.IsolatedAsyncioTestCase):
    async def test_catalog_filters_unauthenticated_and_unavailable_models(self) -> None:
        payload = {
            "provider": "gemini",
            "model": "gemini-current",
            "providers": [
                {
                    "slug": "gemini",
                    "name": "Google AI Studio",
                    "authenticated": True,
                    "is_current": True,
                    "models": ["gemini-current", "gemini-unavailable"],
                    "unavailable_models": ["gemini-unavailable"],
                    "capabilities": {
                        "gemini-current": {"reasoning": True, "fast": True}
                    },
                },
                {
                    "slug": "unused",
                    "name": "Not configured",
                    "authenticated": False,
                    "models": ["should-not-leak"],
                },
            ],
        }

        catalog = HermesService._normalize_model_catalog(payload)

        self.assertEqual(len(catalog["providers"]), 1)
        self.assertEqual(catalog["providers"][0]["id"], "gemini")
        self.assertEqual(
            catalog["providers"][0]["models"],
            [
                {
                    "id": "gemini-current",
                    "free": False,
                    "reasoning": True,
                    "fast": True,
                    "can_disable_reasoning": False,
                }
            ],
        )

    async def test_catalog_marks_available_free_models(self) -> None:
        payload = {
            "provider": "nous",
            "model": "meituan/longcat-2.5-preview:free",
            "providers": [
                {
                    "slug": "nous",
                    "name": "Nous Portal",
                    "authenticated": True,
                    "is_current": True,
                    "free_tier": True,
                    "models": [
                        "meituan/longcat-2.5-preview:free",
                        "openrouter/free",
                        "paid/model",
                        "paid/model:free",
                        "retired/model:free",
                    ],
                    "unavailable_models": ["retired/model:free"],
                    "pricing": {
                        "openrouter/free": {"free": True},
                        "paid/model": {"free": False},
                        "paid/model:free": {"free": False},
                    },
                    "capabilities": {},
                }
            ],
        }

        catalog = HermesService._normalize_model_catalog(payload)
        provider = catalog["providers"][0]

        self.assertTrue(provider["free_tier"])
        self.assertEqual(
            {model["id"]: model["free"] for model in provider["models"]},
            {
                "meituan/longcat-2.5-preview:free": True,
                "openrouter/free": True,
                "paid/model": False,
                "paid/model:free": False,
            },
        )

    async def test_selected_provider_and_model_are_sent_to_hermes(self) -> None:
        requests: list[dict] = []

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/model/options":
                return httpx.Response(
                    200,
                    json={
                        "provider": "gemini",
                        "model": "gemini-current",
                        "providers": [
                            {
                                "slug": "gemini",
                                "name": "Google AI Studio",
                                "authenticated": True,
                                "is_current": True,
                                "models": ["gemini-current"],
                                "capabilities": {},
                            }
                        ],
                    },
                )
            if request.url.path == "/v1/chat/completions":
                requests.append(json.loads(request.content))
                return httpx.Response(
                    200,
                    json={"choices": [{"message": {"content": "connected"}}]},
                )
            return httpx.Response(404)

        service = HermesService(settings())
        await service._client.aclose()
        service._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        try:
            reply = await service.create_chat_completion(
                [{"role": "user", "content": "Hello"}],
                provider="gemini",
                model="gemini-current",
            )
        finally:
            await service.close()

        self.assertEqual(reply, "connected")
        self.assertEqual(requests[0]["provider"], "gemini")
        self.assertEqual(requests[0]["model"], "gemini-current")

    async def test_default_uses_preferred_free_model_then_catalog_fallback(self) -> None:
        preferred = "preferred/model:free"
        fallback = "backup/model:free"
        requests = []
        provider = {
            "slug": "nous",
            "authenticated": True,
            "models": ["paid/model", fallback, preferred],
            "unavailable_models": [],
        }

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/model/options":
                return httpx.Response(200, json={"providers": [provider]})
            payload = json.loads(request.content)
            requests.append(payload)
            if payload["stream"]:
                return httpx.Response(
                    200,
                    text='data: {"choices":[{"delta":{"content":"Ready"}}]}\n\ndata: [DONE]\n\n',
                )
            return httpx.Response(200, json={"choices": [{"message": {"content": "Ready"}}]})

        service = HermesService(settings(free_provider="nous", model=preferred))
        await service._client.aclose()
        service._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(service.close)
        messages = [{"role": "user", "content": "Hello"}]
        self.assertEqual(await service.create_chat_completion(messages), "Ready")
        self.assertEqual((requests[0]["provider"], requests[0]["model"]), ("nous", preferred))

        provider["unavailable_models"] = [preferred]
        catalog = await service.get_model_catalog(force_refresh=True)
        self.assertEqual((catalog["default_provider"], catalog["default_model"]), ("nous", fallback))
        events = [event async for event in service.stream_chat_completion(messages)]
        self.assertEqual((requests[1]["provider"], requests[1]["model"]), ("nous", fallback))
        self.assertEqual(events[0], {"type": "model", "provider": "nous", "model": fallback})
        self.assertEqual(events[1], {"type": "delta", "content": "Ready"})

    async def test_cold_provider_catalog_is_refreshed_once_before_choosing_default(self) -> None:
        preferred = "upstage/solar-mini4:free"
        refresh_flags = []

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/api/model/options")
            refresh = request.url.params.get("refresh")
            refresh_flags.append(refresh)
            return httpx.Response(
                200,
                json={
                    "providers": [
                        {
                            "slug": "nous",
                            "authenticated": True,
                            "models": [preferred, "paid/model"],
                            "unavailable_models": ["paid/model"] if refresh else [preferred, "paid/model"],
                            "pricing": {preferred: {"free": True}} if refresh else {},
                        }
                    ]
                },
            )

        service = HermesService(settings(free_provider="nous", model=preferred))
        await service._client.aclose()
        service._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(service.close)
        self.assertEqual((await service.get_model_catalog())["default_model"], preferred)
        self.assertEqual((await service.get_model_catalog())["default_model"], preferred)
        self.assertEqual(refresh_flags, [None, "1"])

    async def test_no_free_default_does_not_send_to_a_paid_or_other_provider(self) -> None:
        refresh_flags = []

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.method, "GET", "No completion should be attempted")
            refresh_flags.append(request.url.params.get("refresh"))
            return httpx.Response(
                200,
                json={
                    "providers": [
                        {"slug": "nous", "authenticated": True, "models": ["paid/model"]},
                        {"slug": "other", "authenticated": True, "models": ["other/model:free"]},
                    ]
                },
            )

        service = HermesService(settings(free_provider="nous", model="paid/model"))
        await service._client.aclose()
        service._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(service.close)
        self.assertIsNone((await service.get_model_catalog())["default_model"])
        with self.assertRaisesRegex(HermesModelNotAvailableError, "No free Hermes model"):
            await service.create_chat_completion([{"role": "user", "content": "Hello"}])
        self.assertEqual(refresh_flags, [None, "1"])

    async def test_invalid_catalog_is_rejected(self) -> None:
        with self.assertRaises(HermesInvalidResponseError):
            HermesService._normalize_model_catalog({"providers": "invalid"})


if __name__ == "__main__":
    unittest.main()
