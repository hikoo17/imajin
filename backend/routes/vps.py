"""Authenticated VPS overview and historical metric routes."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request

from models.auth import User
from schemas.vps import VpsMetricsHistoryResponse, VpsOverviewResponse
from services.auth import get_current_user


router = APIRouter(prefix="/api/vps", tags=["VPS monitoring"])


def _service(request: Request):
    return request.app.state.vps_monitoring


@router.get("/overview", response_model=VpsOverviewResponse)
async def overview(
    request: Request,
    _user: Annotated[User, Depends(get_current_user)],
    source_id: Annotated[
        str | None,
        Query(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$"),
    ] = None,
) -> dict:
    return _service(request).overview(source_id=source_id)


@router.get("/metrics", response_model=VpsMetricsHistoryResponse)
async def metrics(
    request: Request,
    _user: Annotated[User, Depends(get_current_user)],
    period: Literal["1h", "6h", "24h", "7d", "30d"] = "24h",
    source_id: Annotated[
        str | None,
        Query(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$"),
    ] = None,
) -> dict:
    return _service(request).metrics(period=period, source_id=source_id)
