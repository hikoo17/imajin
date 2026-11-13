"""Admin-only user management endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from models.auth import AuthSession, User
from schemas.auth import (
    PasswordResetRequest,
    UserCreateRequest,
    UserResponse,
    UserUpdateRequest,
)
from services.auth import hash_password, require_admin, revoke_user_sessions


router = APIRouter(prefix="/api/admin/users", tags=["user-management"])


def _user_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


def _active_admin_count(db: Session) -> int:
    return int(
        db.scalar(
            select(func.count(User.id)).where(
                User.role == "admin",
                User.is_active.is_(True),
            )
        )
        or 0
    )


@router.get("", response_model=list[UserResponse])
def list_users(
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> list[UserResponse]:
    users = db.scalars(select(User).order_by(User.created_at.asc(), User.id.asc())).all()
    return [UserResponse.model_validate(user) for user in users]


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    user = User(
        username=payload.username,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username already exists") from exc
    db.refresh(user)
    return UserResponse.model_validate(user)


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> UserResponse:
    target = _user_or_404(db, user_id)
    role_changed = payload.role is not None and payload.role != target.role
    active_changed = payload.is_active is not None and payload.is_active != target.is_active
    removing_admin_access = target.role == "admin" and (
        (role_changed and payload.role == "pegawai")
        or (active_changed and payload.is_active is False)
    )
    if target.id == admin.id and removing_admin_access:
        raise HTTPException(status_code=400, detail="You cannot remove your own admin access")
    if removing_admin_access and _active_admin_count(db) <= 1:
        raise HTTPException(status_code=400, detail="At least one active admin is required")

    if payload.full_name is not None:
        target.full_name = payload.full_name
    if role_changed:
        target.role = payload.role
    if active_changed:
        target.is_active = payload.is_active
    db.commit()
    db.refresh(target)
    if role_changed or active_changed:
        revoke_user_sessions(db, target.id)
    return UserResponse.model_validate(target)


@router.post("/{user_id}/password")
def reset_password(
    user_id: int,
    payload: PasswordResetRequest,
    _admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    target = _user_or_404(db, user_id)
    target.password_hash = hash_password(payload.password)
    db.commit()
    revoke_user_sessions(db, target.id)
    return {"status": "ok"}


@router.delete("/{user_id}")
def delete_user(
    user_id: int,
    admin: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    target = _user_or_404(db, user_id)
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    if target.role == "admin" and target.is_active and _active_admin_count(db) <= 1:
        raise HTTPException(status_code=400, detail="At least one active admin is required")
    db.execute(delete(AuthSession).where(AuthSession.user_id == target.id))
    db.delete(target)
    db.commit()
    return {"status": "ok"}
