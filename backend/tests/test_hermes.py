from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

import httpx

from services.hermes import HermesInvalidResponseError, HermesService


def settings() -> SimpleNamespace:
    return SimpleNamespace(
        hermes_connect_timeout=2.0,
        hermes_request_timeout=10.0,
        hermes_configured=True,
        hermes_api_key="test-key",
        hermes_model="hermes-agent",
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
                        "retired/model:free",
                    ],
                    "unavailable_models": ["retired/model:free"],
                    "pricing": {
                        "openrouter/free": {"free": True},
                        "paid/model": {"free": False},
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

    async def test_invalid_catalog_is_rejected(self) -> None:
        with self.assertRaises(HermesInvalidResponseError):
            HermesService._normalize_model_catalog({"providers": "invalid"})


if __name__ == "__main__":
    unittest.main()
