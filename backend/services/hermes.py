"""Small HTTPX client for Hermes' OpenAI-compatible API."""

from __future__ import annotations

import logging
import json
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


class HermesService:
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

    async def create_chat_completion(self, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self.settings.hermes_model,
            "messages": messages,
            "stream": False,
        }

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
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield normalized events from Hermes' Chat Completions SSE stream."""
        payload = {
            "model": self.settings.hermes_model,
            "messages": messages,
            "stream": True,
        }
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
