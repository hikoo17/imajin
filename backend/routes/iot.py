"""HTTP and WebSocket transport for the isolated AWS IoT service."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect

from models.auth import User
from schemas.iot import (
    ActivityCommandPublishedResponse,
    ActivityCommandRequest,
    DemoResetPublishedResponse,
    DeviceStatusResponse,
    VpsMetricsResponse,
)
from services.aws_iot import (
    AwsIotDeviceOfflineError,
    AwsIotNotConfiguredError,
    AwsIotPublishError,
    AwsIotRateLimitError,
    AwsIotRealtimeUnavailableError,
    AwsIotService,
)
from services.auth import get_current_user, require_admin, websocket_user


router = APIRouter()


def _service(request: Request) -> AwsIotService:
    return request.app.state.iot


async def _publish_activity(
    service: AwsIotService, payload: ActivityCommandRequest
) -> dict:
    try:
        return await service.publish_activity(
            activity=payload.activity,
            area=payload.area,
        )
    except AwsIotRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="IoT commands are being sent too quickly. Please wait and retry.",
            headers={"Retry-After": f"{exc.retry_after:.1f}"},
        ) from exc
    except AwsIotNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AwsIotRealtimeUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AwsIotDeviceOfflineError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AwsIotPublishError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/api/iot/status", response_model=DeviceStatusResponse)
async def iot_status(
    request: Request,
    _user: Annotated[User, Depends(get_current_user)],
) -> dict:
    return _service(request).get_status()


@router.get("/api/iot/metrics", response_model=VpsMetricsResponse)
async def vps_metrics(
    request: Request,
    _user: Annotated[User, Depends(get_current_user)],
) -> dict:
    return _service(request).get_metrics()


@router.post(
    "/api/iot/activity",
    response_model=ActivityCommandPublishedResponse,
)
async def report_activity(
    payload: ActivityCommandRequest,
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
) -> dict:
    return await _publish_activity(_service(request), payload)


@router.post(
    "/api/iot/reset-demo",
    response_model=DemoResetPublishedResponse,
)
async def reset_demo(
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
) -> dict:
    try:
        return await _service(request).publish_demo_reset()
    except AwsIotRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="IoT commands are being sent too quickly. Please wait and retry.",
            headers={"Retry-After": f"{exc.retry_after:.1f}"},
        ) from exc
    except AwsIotNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AwsIotPublishError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.websocket("/ws/iot")
async def iot_websocket(websocket: WebSocket) -> None:
    origin = (websocket.headers.get("origin") or "").rstrip("/")
    allowed_origins = websocket.app.state.settings.frontend_origins
    if origin and origin not in allowed_origins:
        await websocket.close(code=1008, reason="Origin is not allowed")
        return

    if websocket_user(websocket) is None:
        await websocket.close(code=1008, reason="Authentication required")
        return

    manager = websocket.app.state.iot_websockets
    service = websocket.app.state.iot
    await manager.connect(websocket)
    try:
        await manager.send_status(websocket, service.get_status())
        await manager.send_metrics(websocket, service.get_metrics())
        while True:
            message = await websocket.receive_text()
            if message == "ping":
                if websocket_user(websocket) is None:
                    await websocket.close(code=1008, reason="Session expired")
                    return
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)
