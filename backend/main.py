"""Local FastAPI proxy between the Vue application and remote Hermes Agent."""

from __future__ import annotations

import asyncio
import logging
import json
import re
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from config import get_settings
from database import SessionLocal, configure_database, create_schema
from models.auth import User
from routes.admin_sessions import router as admin_sessions_router
from routes.admin_users import router as admin_users_router
from routes.auth import router as auth_router
from routes.backups import router as backups_router
from routes.firewall import router as firewall_router
from routes.iot import router as iot_router
from routes.mikrotik import router as mikrotik_router
from routes.security import router as security_router
from routes.security import websocket_router as security_websocket_router
from routes.vps import router as vps_router
from services.aws_iot import AwsIotService
from services.firewall import FirewallService
from services.hermes import (
    HermesAuthenticationError,
    HermesInvalidResponseError,
    HermesModelNotAvailableError,
    HermesNotConfiguredError,
    HermesRateLimitError,
    HermesService,
    HermesTimeoutError,
    HermesUnavailableError,
    HermesUpstreamError,
)
from services.iot_websocket import IotWebSocketManager
from services.mikrotik_monitoring import MikrotikMonitoringService
from services.auth import get_current_user, require_admin, seed_initial_users
from services.backups import BackupService
from services.security import SecurityIngestionService, cleanup_security_data
from services.security_integrations import SecurityIntegrationRegistry
from services.security_rules import seed_detection_rules
from services.security_websocket import SecurityWebSocketManager
from services.vps_monitoring import VpsMonitoringService


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)
settings = get_settings()

MessageText = Annotated[str, StringConstraints(min_length=1, max_length=settings.max_message_length)]
ModelText = Annotated[str, StringConstraints(min_length=1, max_length=200)]
ProviderText = Annotated[str, StringConstraints(min_length=1, max_length=100)]


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: MessageText


class ChatRequest(BaseModel):
    message: MessageText
    conversation_id: str | None = Field(default=None, max_length=128)
    request_id: str | None = Field(default=None, max_length=128)
    model: ModelText | None = None
    provider: ProviderText | None = None
    history: list[HistoryMessage] = Field(
        default_factory=list,
        max_length=settings.max_history_messages,
    )

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must not be blank")
        return value

    @field_validator("conversation_id")
    @classmethod
    def validate_conversation_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if not re.fullmatch(r"[A-Za-z0-9._:-]+", value):
            raise ValueError("conversation_id contains unsupported characters")
        return value

    @field_validator("request_id")
    @classmethod
    def validate_request_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if not re.fullmatch(r"[A-Za-z0-9._:-]+", value):
            raise ValueError("request_id contains unsupported characters")
        return value

    @field_validator("model", "provider")
    @classmethod
    def validate_model_identifier(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value or any(ord(character) < 32 for character in value):
            raise ValueError("model selection contains unsupported characters")
        return value

    @model_validator(mode="after")
    def model_and_provider_must_be_paired(self) -> "ChatRequest":
        if bool(self.model) != bool(self.provider):
            raise ValueError("model and provider must be selected together")
        return self


class ChatResponse(BaseModel):
    reply: str
    conversation_id: str


class ApprovalRequest(BaseModel):
    run_id: str = Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9._:-]+$")
    request_id: str = Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9._:-]+$")
    execution_generation: int = Field(ge=0)
    choice: Literal["once", "deny"]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    hermes_connected: bool


class PublicConfigResponse(BaseModel):
    app_name: str = "IMAJIN"
    model: str
    max_message_length: int


class ModelOptionResponse(BaseModel):
    id: str
    free: bool
    reasoning: bool
    fast: bool
    can_disable_reasoning: bool


class ModelProviderResponse(BaseModel):
    id: str
    name: str
    current: bool
    free_tier: bool | None
    models: list[ModelOptionResponse]


class ModelCatalogResponse(BaseModel):
    default_model: str
    active_provider: str | None
    active_model: str | None
    providers: list[ModelProviderResponse]


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_database(settings.database_url)
    create_schema()
    with SessionLocal() as db:
        seed_initial_users(db, settings)
        seed_detection_rules(db)
    cleanup_security_data(
        event_retention_days=settings.security_event_retention_days,
        raw_retention_days=settings.security_raw_retention_days,
    )
    vps_monitoring = VpsMonitoringService(
        retention_days=settings.vps_metrics_retention_days,
        stale_seconds=settings.vps_metrics_stale_seconds,
    )
    vps_monitoring.cleanup()
    mikrotik_monitoring = MikrotikMonitoringService(
        retention_days=settings.mikrotik_metrics_retention_days,
        stale_seconds=settings.mikrotik_metrics_stale_seconds,
    )
    mikrotik_monitoring.cleanup()

    loop = asyncio.get_running_loop()
    websocket_manager = IotWebSocketManager()
    security_websocket_manager = SecurityWebSocketManager()
    security_ingestion = SecurityIngestionService(
        event_retention_days=settings.security_event_retention_days,
        raw_retention_days=settings.security_raw_retention_days,
    )

    def broadcast_iot_status(status: dict) -> None:
        if loop.is_closed():
            return

        def enqueue() -> None:
            asyncio.create_task(websocket_manager.broadcast_status(status))

        loop.call_soon_threadsafe(enqueue)

    def broadcast_vps_metrics(metrics: dict) -> None:
        if loop.is_closed():
            return

        def enqueue() -> None:
            asyncio.create_task(websocket_manager.broadcast_metrics(metrics))

        loop.call_soon_threadsafe(enqueue)

    def ingest_security(payload: dict) -> bool:
        messages = security_ingestion.ingest(payload)
        if messages is None:
            return False
        if not messages or loop.is_closed():
            return True

        def enqueue() -> None:
            for message in messages:
                asyncio.create_task(security_websocket_manager.broadcast(message))

        loop.call_soon_threadsafe(enqueue)
        return True

    app.state.settings = settings
    app.state.hermes = HermesService(settings)
    app.state.backups = BackupService(settings)
    app.state.firewall = FirewallService(settings.firewall_control_socket)
    app.state.iot_websockets = websocket_manager
    app.state.security_websockets = security_websocket_manager
    app.state.security_ingestion = security_ingestion
    app.state.security_integrations = SecurityIntegrationRegistry()
    app.state.vps_monitoring = vps_monitoring
    app.state.mikrotik_monitoring = mikrotik_monitoring
    app.state.iot = AwsIotService(
        settings,
        on_status=broadcast_iot_status,
        on_metrics=broadcast_vps_metrics,
        on_metrics_snapshot=vps_monitoring.ingest,
        on_security=ingest_security,
        on_mikrotik_metrics=mikrotik_monitoring.ingest_payload,
    )
    await app.state.iot.start()
    try:
        yield
    finally:
        await app.state.iot.stop()
        await app.state.hermes.close()


app = FastAPI(
    title="IMAJIN API",
    version="1.3.0",
    docs_url="/docs",
    redoc_url=None,
    lifespan=lifespan,
)

if settings.frontend_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.frontend_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type"],
    )


@app.middleware("http")
async def verify_browser_origin(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.url.path.startswith("/api/"):
        origin = (request.headers.get("origin") or "").rstrip("/")
        if origin and origin not in settings.frontend_origins:
            return JSONResponse(status_code=403, content={"detail": "Origin is not allowed"})
    return await call_next(request)


app.include_router(auth_router)
app.include_router(admin_users_router)
app.include_router(admin_sessions_router)
app.include_router(backups_router)
app.include_router(firewall_router)
app.include_router(iot_router)
app.include_router(mikrotik_router)
app.include_router(vps_router)
app.include_router(security_router)
app.include_router(security_websocket_router)


@app.get("/api/health", response_model=HealthResponse)
async def health(
    request: Request,
    _user: Annotated[User, Depends(get_current_user)],
) -> HealthResponse:
    connected = await request.app.state.hermes.is_reachable()
    return HealthResponse(hermes_connected=connected)


@app.get("/api/config", response_model=PublicConfigResponse)
async def public_config() -> PublicConfigResponse:
    return PublicConfigResponse(
        model=settings.hermes_model,
        max_message_length=settings.max_message_length,
    )


def _model_discovery_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HermesNotConfiguredError):
        return HTTPException(status_code=503, detail="Hermes API is not configured")
    if isinstance(exc, HermesAuthenticationError):
        return HTTPException(status_code=502, detail="Hermes authentication failed")
    if isinstance(exc, HermesRateLimitError):
        return HTTPException(
            status_code=429, detail="Hermes is busy. Please try again shortly."
        )
    if isinstance(exc, HermesTimeoutError):
        return HTTPException(status_code=504, detail="Hermes model discovery timed out")
    if isinstance(exc, HermesUnavailableError):
        return HTTPException(status_code=503, detail="Hermes is unreachable")
    return HTTPException(status_code=502, detail="Hermes returned an invalid model catalog")


@app.get("/api/models", response_model=ModelCatalogResponse)
async def models(
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
    refresh: bool = False,
) -> ModelCatalogResponse:
    try:
        catalog = await request.app.state.hermes.get_model_catalog(force_refresh=refresh)
    except (
        HermesNotConfiguredError,
        HermesAuthenticationError,
        HermesRateLimitError,
        HermesTimeoutError,
        HermesUnavailableError,
        HermesInvalidResponseError,
        HermesUpstreamError,
    ) as exc:
        raise _model_discovery_http_error(exc) from exc
    return ModelCatalogResponse.model_validate(catalog)


async def _validate_requested_model(payload: ChatRequest, request: Request) -> None:
    try:
        await request.app.state.hermes.validate_model_selection(
            provider=payload.provider,
            model=payload.model,
        )
    except HermesModelNotAvailableError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (
        HermesNotConfiguredError,
        HermesAuthenticationError,
        HermesRateLimitError,
        HermesTimeoutError,
        HermesUnavailableError,
        HermesInvalidResponseError,
        HermesUpstreamError,
    ) as exc:
        raise _model_discovery_http_error(exc) from exc


@app.post("/api/chat", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
) -> ChatResponse:
    await _validate_requested_model(payload, request)
    conversation_id = payload.conversation_id or str(uuid4())
    messages = [message.model_dump() for message in payload.history]
    messages.append({"role": "user", "content": payload.message})

    try:
        reply = await request.app.state.hermes.create_chat_completion(
            messages,
            model=payload.model,
            provider=payload.provider,
        )
    except HermesNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail="Hermes API is not configured") from exc
    except HermesAuthenticationError as exc:
        raise HTTPException(status_code=502, detail="Hermes authentication failed") from exc
    except HermesRateLimitError as exc:
        raise HTTPException(status_code=429, detail="Hermes is busy. Please try again shortly.") from exc
    except HermesTimeoutError as exc:
        raise HTTPException(status_code=504, detail="Hermes took too long to respond") from exc
    except HermesUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail="Hermes is unreachable. Check the SSH tunnel and EC2 service.",
        ) from exc
    except (HermesInvalidResponseError, HermesUpstreamError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    logger.info("Completed chat request with %d prior messages", len(payload.history))
    return ChatResponse(reply=reply, conversation_id=conversation_id)


def _sse_event(payload: dict) -> str:
    event_name = str(payload.get("type") or "message").replace("\n", "")
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _stream_error_message(exc: Exception) -> str:
    if isinstance(exc, HermesNotConfiguredError):
        return "Hermes API is not configured"
    if isinstance(exc, HermesAuthenticationError):
        return "Hermes authentication failed"
    if isinstance(exc, HermesRateLimitError):
        return "Hermes is busy. Please try again shortly."
    if isinstance(exc, HermesTimeoutError):
        return "Hermes took too long to respond"
    if isinstance(exc, HermesUnavailableError):
        return "Hermes is unreachable. Check the SSH tunnel and EC2 service."
    if isinstance(exc, HermesModelNotAvailableError):
        return str(exc)
    return str(exc) if isinstance(exc, (HermesInvalidResponseError, HermesUpstreamError)) else "Hermes request failed"


@app.post("/api/chat/stream")
async def chat_stream(
    payload: ChatRequest,
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
) -> StreamingResponse:
    await _validate_requested_model(payload, request)
    conversation_id = payload.conversation_id or str(uuid4())
    messages = [message.model_dump() for message in payload.history]
    messages.append({"role": "user", "content": payload.message})

    async def event_stream():
        yield _sse_event(
            {
                "type": "status",
                "message": "Mengirim tugas ke Hermes...",
                "conversation_id": conversation_id,
            }
        )
        try:
            async for event in request.app.state.hermes.stream_chat_completion(
                messages,
                idempotency_key=f"keyza-{payload.request_id}" if payload.request_id else None,
                model=payload.model,
                provider=payload.provider,
            ):
                event["conversation_id"] = conversation_id
                yield _sse_event(event)
        except (
            HermesNotConfiguredError,
            HermesAuthenticationError,
            HermesRateLimitError,
            HermesTimeoutError,
            HermesUnavailableError,
            HermesInvalidResponseError,
            HermesUpstreamError,
            HermesModelNotAvailableError,
        ) as exc:
            logger.warning("Hermes stream ended with %s", type(exc).__name__)
            yield _sse_event(
                {
                    "type": "error",
                    "message": _stream_error_message(exc),
                    "conversation_id": conversation_id,
                }
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/chat/approval")
async def chat_approval(
    payload: ApprovalRequest,
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
) -> dict[str, str]:
    try:
        await request.app.state.hermes.submit_approval(
            run_id=payload.run_id,
            request_id=payload.request_id,
            execution_generation=payload.execution_generation,
            choice=payload.choice,
        )
    except HermesNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail="Hermes API is not configured") from exc
    except HermesAuthenticationError as exc:
        raise HTTPException(status_code=502, detail="Hermes authentication failed") from exc
    except HermesRateLimitError as exc:
        raise HTTPException(status_code=429, detail="Hermes is busy. Please try again shortly.") from exc
    except HermesTimeoutError as exc:
        raise HTTPException(status_code=504, detail="Hermes approval timed out") from exc
    except HermesUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Hermes is unreachable") from exc
    except HermesUpstreamError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"status": "ok"}
