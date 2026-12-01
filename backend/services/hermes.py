"""Small HTTPX client for Hermes' OpenAI-compatible API."""

from __future__ import annotations

import asyncio
import copy
import logging
import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from config import Settings


logger = logging.getLogger(__name__)


class HermesError(Exception):
    """Base class for safe, classified Hermes integration errors."""


class HermesNotConfiguredError(HermesError):
    pass


class HermesUnavailableError(HermesError):
    pass


class HermesTimeoutError(HermesError):
    pass


class HermesAuthenticationError(HermesError):
    pass


class HermesRateLimitError(HermesError):
    pass


class HermesUpstreamError(HermesError):
    pass


class HermesInvalidResponseError(HermesError):
    pass


class HermesModelNotAvailableError(HermesError):
    pass


class HermesService:
    MODEL_CATALOG_TTL_SECONDS = 60.0

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        timeout = httpx.Timeout(
            connect=settings.hermes_connect_timeout,
            read=settings.hermes_request_timeout,
            write=30.0,
            pool=settings.hermes_connect_timeout,
        )
        self._client = httpx.AsyncClient(
            timeout=timeout,
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
            follow_redirects=False,
        )
        self._model_catalog: dict[str, Any] | None = None
        self._model_catalog_expires_at = 0.0
        self._model_catalog_lock = asyncio.Lock()

    async def close(self) -> None:
        await self._client.aclose()

    def _headers(self) -> dict[str, str]:
        if not self.settings.hermes_configured:
            raise HermesNotConfiguredError("Hermes API credentials are not configured")
        return {
            "Authorization": f"Bearer {self.settings.hermes_api_key}",
            "Content-Type": "application/json",
        }

    async def is_reachable(self) -> bool:
        """Confirm that the authenticated OpenAI-compatible surface is reachable."""
        try:
            response = await self._client.get(
                self.settings.models_url,
                headers=self._headers(),
                timeout=httpx.Timeout(
                    connect=self.settings.hermes_connect_timeout,
                    read=self.settings.hermes_connect_timeout,
                    write=self.settings.hermes_connect_timeout,
                    pool=self.settings.hermes_connect_timeout,
                ),
            )
            return response.status_code == httpx.codes.OK
        except (HermesNotConfiguredError, httpx.HTTPError):
            return False

    async def get_model_catalog(self, *, force_refresh: bool = False) -> dict[str, Any]:
        """Return a bounded, browser-safe catalog of authenticated Hermes models."""
        now = time.monotonic()
        if (
            not force_refresh
            and self._model_catalog is not None
            and now < self._model_catalog_expires_at
        ):
            return copy.deepcopy(self._model_catalog)

        async with self._model_catalog_lock:
            now = time.monotonic()
            if (
                not force_refresh
                and self._model_catalog is not None
                and now < self._model_catalog_expires_at
            ):
                return copy.deepcopy(self._model_catalog)

            catalog = await self._fetch_model_catalog(force_refresh=force_refresh)
            if (
                not force_refresh
                and catalog["default_provider"]
                and catalog["default_model"] is None
            ):
                # Hermes can hide models until the provider pricing cache is populated.
                catalog = await self._fetch_model_catalog(force_refresh=True)
            self._model_catalog = catalog
            self._model_catalog_expires_at = (
                time.monotonic() + self.MODEL_CATALOG_TTL_SECONDS
            )
            return copy.deepcopy(catalog)

    async def _fetch_model_catalog(self, *, force_refresh: bool) -> dict[str, Any]:
        try:
            response = await self._client.get(
                self.settings.model_options_url,
                headers=self._headers(),
                params={"refresh": "1"} if force_refresh else None,
            )
        except httpx.TimeoutException as exc:
            logger.warning("Hermes model discovery timed out")
            raise HermesTimeoutError("Hermes model discovery timed out") from exc
        except (httpx.ConnectError, httpx.NetworkError) as exc:
            logger.warning(
                "Hermes model discovery connection failed: %s", type(exc).__name__
            )
            raise HermesUnavailableError("Hermes is unreachable") from exc
        except httpx.HTTPError as exc:
            logger.warning("Hermes model discovery transport failed: %s", type(exc).__name__)
            raise HermesUnavailableError("Hermes model discovery failed") from exc

        self._raise_for_status(response)
        try:
            raw_catalog = response.json()
        except ValueError as exc:
            raise HermesInvalidResponseError("Hermes returned an invalid model catalog") from exc

        default_provider = self.settings.hermes_free_provider or None
        catalog = self._normalize_model_catalog(raw_catalog, allow_empty=bool(default_provider))
        default_model: str | None = self.settings.hermes_model
        if default_provider:
            free_models = [
                model["id"]
                for provider in catalog["providers"]
                if provider["id"] == default_provider
                for model in provider["models"]
                if model["free"]
            ]
            if default_model not in free_models:
                default_model = free_models[0] if free_models else None
        catalog["default_provider"] = default_provider
        catalog["default_model"] = default_model
        return catalog

    async def validate_model_selection(
        self,
        *,
        provider: str | None,
        model: str | None,
    ) -> None:
        if provider is None and model is None:
            return
        if not provider or not model:
            raise HermesModelNotAvailableError(
                "A custom Hermes model requires both provider and model"
            )
        catalog = await self.get_model_catalog()
        for provider_row in catalog["providers"]:
            if provider_row["id"] != provider:
                continue
            if any(model_row["id"] == model for model_row in provider_row["models"]):
                return
            break
        raise HermesModelNotAvailableError(
            "The selected Hermes model is no longer available"
        )

    async def _completion_payload(
        self,
        messages: list[dict[str, str]],
        *,
        stream: bool,
        model: str | None,
        provider: str | None,
    ) -> dict[str, Any]:
        await self.validate_model_selection(provider=provider, model=model)
        if model is None and self.settings.hermes_free_provider:
            catalog = await self.get_model_catalog()
            provider, model = catalog["default_provider"], catalog["default_model"]
            if model is None:
                raise HermesModelNotAvailableError(
                    "No free Hermes model is currently available. Refresh the model catalog and try again."
                )
        payload: dict[str, Any] = {
            "model": model or self.settings.hermes_model,
            "messages": messages,
            "stream": stream,
        }
        if provider:
            payload["provider"] = provider
        return payload

    async def create_chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        provider: str | None = None,
    ) -> str:
        payload = await self._completion_payload(
            messages, stream=False, model=model, provider=provider
        )

        try:
            response = await self._client.post(
                self.settings.chat_completions_url,
                headers=self._headers(),
                json=payload,
            )
        except HermesNotConfiguredError:
            raise
        except httpx.TimeoutException as exc:
            logger.warning("Hermes request timed out")
            raise HermesTimeoutError("Hermes did not respond before the timeout") from exc
        except (httpx.ConnectError, httpx.NetworkError) as exc:
            logger.warning("Hermes connection failed: %s", type(exc).__name__)
            raise HermesUnavailableError("Hermes is unreachable") from exc
        except httpx.HTTPError as exc:
            logger.warning("Hermes transport error: %s", type(exc).__name__)
            raise HermesUnavailableError("Hermes request failed") from exc

        if response.status_code in {httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN}:
            logger.warning("Hermes rejected authentication with status %d", response.status_code)
            raise HermesAuthenticationError("Hermes rejected the configured API key")
        if response.status_code == httpx.codes.TOO_MANY_REQUESTS:
            logger.warning("Hermes rate limited a request")
            raise HermesRateLimitError("Hermes is busy; try again shortly")
        if response.is_error:
            logger.warning("Hermes returned HTTP %d", response.status_code)
            raise HermesUpstreamError(f"Hermes returned HTTP {response.status_code}")

        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            logger.warning("Hermes returned an invalid Chat Completions response")
            raise HermesInvalidResponseError("Hermes returned an invalid response") from exc

        reply = self._text_content(content)
        if not reply.strip():
            raise HermesInvalidResponseError("Hermes returned an empty response")
        return reply

    async def stream_chat_completion(
        self,
        messages: list[dict[str, str]],
        *,
        idempotency_key: str | None = None,
        model: str | None = None,
        provider: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield normalized events from Hermes' Chat Completions SSE stream."""
        payload = await self._completion_payload(
            messages, stream=True, model=model, provider=provider
        )
        headers = self._headers()
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key

        try:
            async with self._client.stream(
                "POST",
                self.settings.chat_completions_url,
                headers=headers,
                json=payload,
            ) as response:
                self._raise_for_status(response)
                if model is None and payload.get("provider"):
                    yield {"type": "model", "model": payload["model"], "provider": payload["provider"]}
                done_emitted = False
                reasoning_started = False

                async for event_name, raw_data in self._iter_sse(response):
                    if raw_data == "[DONE]":
                        done_emitted = True
                        yield {"type": "done"}
                        continue

                    try:
                        data = json.loads(raw_data)
                    except json.JSONDecodeError:
                        continue

                    if event_name == "hermes.tool.progress":
                        yield {
                            "type": "tool",
                            "tool": self._bounded_text(data.get("tool"), 100),
                            "label": self._bounded_text(data.get("label") or data.get("tool"), 300),
                            "status": "completed" if data.get("status") == "completed" else "running",
                            "tool_call_id": self._bounded_text(data.get("toolCallId"), 160),
                        }
                        continue

                    if event_name == "hermes.status":
                        yield {
                            "type": "status",
                            "kind": self._bounded_text(data.get("kind"), 100),
                            "message": self._bounded_text(data.get("text"), 500),
                        }
                        continue

                    if event_name == "approval.request":
                        yield {
                            "type": "approval",
                            "run_id": self._bounded_text(data.get("run_id"), 160),
                            "request_id": self._bounded_text(
                                data.get("prompt_id") or data.get("request_id"), 160
                            ),
                            "execution_generation": data.get("execution_generation"),
                            "command": self._bounded_text(
                                data.get("command") or data.get("description"), 500
                            ),
                            "choices": [
                                choice
                                for choice in data.get("choices", [])
                                if choice in {"once", "deny"}
                            ],
                        }
                        continue

                    choices = data.get("choices") if isinstance(data, dict) else None
                    if not isinstance(choices, list):
                        continue

                    for choice in choices:
                        if not isinstance(choice, dict):
                            continue
                        delta = choice.get("delta") or {}
                        content = delta.get("content") if isinstance(delta, dict) else None
                        if isinstance(content, str) and content:
                            yield {"type": "delta", "content": content}

                        reasoning = delta.get("reasoning_content") if isinstance(delta, dict) else None
                        if isinstance(reasoning, str) and reasoning and not reasoning_started:
                            reasoning_started = True
                            yield {"type": "reasoning"}

                        finish_reason = choice.get("finish_reason")
                        if finish_reason:
                            error = data.get("error") or {}
                            yield {
                                "type": "finish",
                                "finish_reason": str(finish_reason),
                                "error": self._bounded_text(
                                    error.get("message") if isinstance(error, dict) else error,
                                    500,
                                ),
                                "completion_id": self._bounded_text(data.get("id"), 160),
                            }

                if not done_emitted:
                    yield {"type": "done"}
        except HermesError:
            raise
        except httpx.TimeoutException as exc:
            logger.warning("Hermes streaming request timed out")
            raise HermesTimeoutError("Hermes did not respond before the timeout") from exc
        except (httpx.ConnectError, httpx.NetworkError) as exc:
            logger.warning("Hermes streaming connection failed: %s", type(exc).__name__)
            raise HermesUnavailableError("Hermes is unreachable") from exc
        except httpx.HTTPError as exc:
            logger.warning("Hermes streaming transport error: %s", type(exc).__name__)
            raise HermesUnavailableError("Hermes request failed") from exc

    async def submit_approval(
        self,
        *,
        run_id: str,
        request_id: str,
        execution_generation: int,
        choice: str,
    ) -> None:
        try:
            response = await self._client.post(
                f"{self.settings.hermes_api_url}/runs/{run_id}/approval",
                headers=self._headers(),
                json={
                    "request_id": request_id,
                    "execution_generation": execution_generation,
                    "choice": choice,
                },
            )
        except HermesNotConfiguredError:
            raise
        except httpx.TimeoutException as exc:
            raise HermesTimeoutError("Hermes approval timed out") from exc
        except (httpx.ConnectError, httpx.NetworkError) as exc:
            raise HermesUnavailableError("Hermes is unreachable") from exc
        except httpx.HTTPError as exc:
            raise HermesUnavailableError("Hermes approval request failed") from exc
        self._raise_for_status(response)

    @staticmethod
    async def _iter_sse(response: httpx.Response) -> AsyncIterator[tuple[str, str]]:
        event_name = "message"
        data_lines: list[str] = []
        async for line in response.aiter_lines():
            if not line:
                if data_lines:
                    yield event_name, "\n".join(data_lines)
                event_name = "message"
                data_lines = []
                continue
            if line.startswith(":"):
                continue
            field, separator, value = line.partition(":")
            if separator and value.startswith(" "):
                value = value[1:]
            if field == "event":
                event_name = value or "message"
            elif field == "data":
                data_lines.append(value)
        if data_lines:
            yield event_name, "\n".join(data_lines)

    @staticmethod
    def _bounded_text(value: Any, limit: int) -> str:
        return str(value or "").strip()[:limit]

    @classmethod
    def _normalize_model_catalog(cls, payload: Any, *, allow_empty: bool = False) -> dict[str, Any]:
        if not isinstance(payload, dict) or not isinstance(payload.get("providers"), list):
            raise HermesInvalidResponseError("Hermes returned an invalid model catalog")

        active_provider = cls._catalog_text(payload.get("provider"), 100)
        active_model = cls._catalog_text(payload.get("model"), 200)
        providers: list[dict[str, Any]] = []

        for raw_provider in payload["providers"][:100]:
            if (
                not isinstance(raw_provider, dict)
                or raw_provider.get("authenticated") is not True
            ):
                continue
            provider_id = cls._catalog_text(
                raw_provider.get("slug") or raw_provider.get("id"), 100
            )
            if not provider_id:
                continue
            provider_name = cls._catalog_text(raw_provider.get("name"), 120) or provider_id
            raw_models = raw_provider.get("models")
            if not isinstance(raw_models, list):
                continue
            unavailable = {
                model_id
                for item in (raw_provider.get("unavailable_models") or [])
                if (model_id := cls._catalog_text(item, 200))
            }
            capabilities = raw_provider.get("capabilities")
            if not isinstance(capabilities, dict):
                capabilities = {}
            pricing = raw_provider.get("pricing")
            if not isinstance(pricing, dict):
                pricing = {}

            models: list[dict[str, Any]] = []
            seen_models: set[str] = set()
            for raw_model in raw_models[:500]:
                raw_model_is_free = None
                if isinstance(raw_model, dict):
                    model_value = (
                        raw_model.get("id")
                        or raw_model.get("model")
                        or raw_model.get("slug")
                        or raw_model.get("name")
                    )
                    raw_model_is_free = raw_model.get("free")
                else:
                    model_value = raw_model
                model_id = cls._catalog_text(model_value, 200)
                if not model_id or model_id in unavailable or model_id in seen_models:
                    continue
                seen_models.add(model_id)
                model_capabilities = capabilities.get(model_id)
                if not isinstance(model_capabilities, dict):
                    model_capabilities = {}
                model_pricing = pricing.get(model_id)
                if not isinstance(model_pricing, dict):
                    model_pricing = {}
                is_free = model_pricing.get("free")
                if not isinstance(is_free, bool):
                    is_free = raw_model_is_free
                if not isinstance(is_free, bool):
                    is_free = model_id.lower().endswith((":free", "-free"))
                models.append(
                    {
                        "id": model_id,
                        "free": is_free,
                        "reasoning": model_capabilities.get("reasoning") is True,
                        "fast": model_capabilities.get("fast") is True,
                        "can_disable_reasoning": model_capabilities.get(
                            "can_disable_reasoning"
                        )
                        is True,
                    }
                )

            if not models:
                continue
            free_tier = raw_provider.get("free_tier")
            providers.append(
                {
                    "id": provider_id,
                    "name": provider_name,
                    "current": raw_provider.get("is_current") is True,
                    "free_tier": free_tier if isinstance(free_tier, bool) else None,
                    "models": models,
                }
            )

        providers.sort(key=lambda item: (not item["current"], item["name"].lower()))
        if not providers and not allow_empty:
            raise HermesInvalidResponseError(
                "Hermes did not return any authenticated, available models"
            )
        return {
            "default_model": "hermes-agent",
            "active_provider": active_provider,
            "active_model": active_model,
            "providers": providers,
        }

    @staticmethod
    def _catalog_text(value: Any, maximum: int) -> str | None:
        if not isinstance(value, str):
            return None
        value = value.strip()
        if (
            not value
            or len(value) > maximum
            or any(ord(character) < 32 for character in value)
        ):
            return None
        return value

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.status_code in {httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN}:
            raise HermesAuthenticationError("Hermes rejected the configured API key")
        if response.status_code == httpx.codes.TOO_MANY_REQUESTS:
            raise HermesRateLimitError("Hermes is busy; try again shortly")
        if response.is_error:
            raise HermesUpstreamError(f"Hermes returned HTTP {response.status_code}")

    @staticmethod
    def _text_content(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, dict) and isinstance(item.get("text"), str):
                    parts.append(item["text"])
            return "\n".join(parts)
        raise HermesInvalidResponseError("Hermes response content was not text")
