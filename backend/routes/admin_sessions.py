"""Admin-only active-session monitoring and revocation endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from database import get_db
from models.auth import AuthSession, User
from schemas.auth import AuthSessionResponse
from services.auth import require_admin, token_digest, utc_now


router = APIRouter(prefix="/api/admin/sessions", tags=["session-management"])


def _current_token_hash(request: Request) -> str | None:
    settings = request.app.state.settings
    token = request.cookies.get(settings.auth_cookie_name)
    return token_digest(token) if token else None


@router.get("", response_model=list[AuthSessionResponse])
def list_active_sessions(
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[AuthSessionResponse]:
    now = utc_now()
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))
    db.commit()

    current_hash = _current_token_hash(request)
    rows = db.execute(
        select(AuthSession, User)
        .join(User, User.id == AuthSession.user_id)
        .where(AuthSession.expires_at > now)
        .order_by(
            func.coalesce(AuthSession.last_seen_at, AuthSession.created_at).desc(),
            AuthSession.id.desc(),
        )
    ).all()
    return [
        AuthSessionResponse(
            id=auth_session.id,
            user_id=user.id,
            username=user.username,
            full_name=user.full_name,
            role=user.role,
            ip_address=auth_session.ip_address,
            user_agent=auth_session.user_agent,
            created_at=auth_session.created_at,
            last_seen_at=auth_session.last_seen_at or auth_session.created_at,
            expires_at=auth_session.expires_at,
            is_current=auth_session.token_hash == current_hash,
        )
        for auth_session, user in rows
    ]


@router.delete("/{session_id}")
def revoke_session(
    session_id: int,
    request: Request,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    auth_session = db.get(AuthSession, session_id)
    if auth_session is None or auth_session.expires_at <= utc_now():
        raise HTTPException(status_code=404, detail="Session not found")
    if auth_session.token_hash == _current_token_hash(request):
        raise HTTPException(
            status_code=400,
            detail="Use the normal logout action for your current session",
        )

    db.delete(auth_session)
    db.commit()
    return {"status": "ok"}


@router.delete("/users/{user_id}")
def revoke_user_active_sessions(
    user_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str | int]:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")

    statement = delete(AuthSession).where(AuthSession.user_id == user_id)
    if target.id == admin.id:
        current_hash = _current_token_hash(request)
        if current_hash:
            statement = statement.where(AuthSession.token_hash != current_hash)

    result = db.execute(statement)
    db.commit()
    return {"status": "ok", "revoked": max(result.rowcount or 0, 0)}
