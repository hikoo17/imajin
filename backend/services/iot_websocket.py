"""Connection manager for browser IoT status WebSockets."""

from __future__ import annotations

from typing import Any

from fastapi import WebSocket


class IotWebSocketManager:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def send_status(self, websocket: WebSocket, status: dict[str, Any]) -> None:
        await websocket.send_json(self.status_message(status))

    async def send_metrics(self, websocket: WebSocket, metrics: dict[str, Any]) -> None:
        await websocket.send_json(self.metrics_message(metrics))

    async def broadcast_status(self, status: dict[str, Any]) -> None:
        message = self.status_message(status)
        disconnected: list[WebSocket] = []
        for websocket in tuple(self._connections):
            try:
                await websocket.send_json(message)
            except Exception:
                disconnected.append(websocket)
        for websocket in disconnected:
            self.disconnect(websocket)

    async def broadcast_metrics(self, metrics: dict[str, Any]) -> None:
        message = self.metrics_message({"latest": metrics})
        disconnected: list[WebSocket] = []
        for websocket in tuple(self._connections):
            try:
                await websocket.send_json(message)
            except Exception:
                disconnected.append(websocket)
        for websocket in disconnected:
            self.disconnect(websocket)

    @staticmethod
    def status_message(status: dict[str, Any]) -> dict[str, Any]:
        return {"type": "device_status", "data": status}

    @staticmethod
    def metrics_message(metrics: dict[str, Any]) -> dict[str, Any]:
        return {"type": "vps_metrics", "data": metrics}
