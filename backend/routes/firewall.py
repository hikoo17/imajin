"""Admin-only port inventory and controls for preapproved inbound IPv4 rules."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response

from models.auth import User
from schemas.firewall import (
    FirewallPort,
    FirewallPortChange,
    FirewallPortList,
    FirewallTarget,
    PortProtocol,
    VpsListenerList,
)
from services.auth import require_admin
from services.firewall import FirewallControlError
from services.vps_listeners import VpsListenersUnavailable, list_vps_listeners


router = APIRouter(prefix="/api/admin/ports", tags=["firewall"])
logger = logging.getLogger(__name__)
Admin = Annotated[User, Depends(require_admin)]
PortNumber = Annotated[int, Path(ge=1, le=65535)]

ERRORS = {
    "not_configured": (503, "Kontrol firewall belum dikonfigurasi untuk perangkat ini."),
    "not_found": (404, "Port ini tidak terdaftar untuk kontrol firewall."),
    "conflict": (409, "Aturan firewall tidak sesuai konfigurasi. Periksa aturan sebelum mencoba lagi."),
    "busy": (503, "Kontrol firewall sedang digunakan."),
    "unavailable": (503, "Status aturan firewall tidak dapat dipastikan."),
}


def _http_error(exc: FirewallControlError) -> HTTPException:
    status, detail = ERRORS.get(exc.code, ERRORS["unavailable"])
    return HTTPException(status_code=status, detail=detail)


@router.get("/{target}", response_model=FirewallPortList)
def list_ports(target: FirewallTarget, request: Request, response: Response, _admin: Admin):
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return request.app.state.firewall.list_ports(target)
    except FirewallControlError as exc:
        raise _http_error(exc) from exc


@router.get("/vps/listeners", response_model=VpsListenerList)
def list_listeners(response: Response, _admin: Admin):
    response.headers["Cache-Control"] = "private, no-store"
    try:
        return list_vps_listeners()
    except VpsListenersUnavailable as exc:
        raise HTTPException(status_code=503, detail="Daftar port layanan VPS tidak dapat dibaca.") from exc


@router.patch("/{target}/{protocol}/{port}", response_model=FirewallPort)
def set_port(
    target: FirewallTarget,
    protocol: PortProtocol,
    port: PortNumber,
    payload: FirewallPortChange,
    request: Request,
    response: Response,
    admin: Admin,
):
    if request.headers.get("origin") not in request.app.state.settings.frontend_origins:
        raise HTTPException(status_code=403, detail="Origin is not allowed")
    response.headers["Cache-Control"] = "private, no-store"
    audit = (admin.id, target, protocol, port, payload.state)
    logger.info("Firewall change requested actor=%s target=%s protocol=%s port=%s state=%s", *audit)
    try:
        rule = request.app.state.firewall.set_port(target, protocol, port, payload.state)
    except FirewallControlError as exc:
        logger.warning(
            "Firewall change not confirmed actor=%s target=%s protocol=%s port=%s state=%s result=%s",
            *audit, exc.code,
        )
        raise _http_error(exc) from exc
    logger.info("Firewall state verified actor=%s target=%s protocol=%s port=%s state=%s", *audit)
    return rule
