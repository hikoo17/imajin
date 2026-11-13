"""Optional extension contracts; deterministic detection never depends on these."""

from __future__ import annotations

from typing import Any, Protocol


SEVERITY_RANK = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


class SecurityAnalysisProvider(Protocol):
    """Future read-only incident explanation provider, such as Hermes."""

    async def explain_incident(self, incident: dict[str, Any]) -> str: ...


class SecurityNotificationSink(Protocol):
    """Future Telegram, web, or IoT notification destination."""

    async def notify(self, event: dict[str, Any], *, severity: str) -> None: ...


class SecurityIntegrationRegistry:
    """Holds optional integrations without coupling them to event ingestion."""

    def __init__(self) -> None:
        self.analysis_provider: SecurityAnalysisProvider | None = None
        self.notification_sinks: list[tuple[SecurityNotificationSink, str]] = []

    def register_analysis_provider(self, provider: SecurityAnalysisProvider) -> None:
        self.analysis_provider = provider

    def register_notification_sink(
        self,
        sink: SecurityNotificationSink,
        *,
        minimum_severity: str = "high",
    ) -> None:
        if minimum_severity not in SEVERITY_RANK:
            raise ValueError("minimum_severity is invalid")
        self.notification_sinks.append((sink, minimum_severity))

    async def notify(self, event: dict[str, Any], *, severity: str) -> None:
        """Dispatch to configured sinks; core ingestion does not call this implicitly."""
        event_rank = SEVERITY_RANK.get(severity, -1)
        for sink, minimum in tuple(self.notification_sinks):
            if event_rank >= SEVERITY_RANK[minimum]:
                await sink.notify(event, severity=severity)
