"""Password hashing, database sessions, and authorization dependencies."""

from __future__ import annotations

import base64
import hashlib
import hmac
from ipaddress import ip_address as parse_ip_address
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, WebSocket, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from config import Settings
from database import SessionLocal, get_db
from models.auth import AuthSession, User


logger = logging.getLogger(__name__)
PASSWORD_SCHEME = "pbkdf2_sha256"
PASSWORD_ITERATIONS = 600_000
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]{3,64}$")
SESSION_TOUCH_INTERVAL = timedelta(seconds=60)


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def normalize_username(value: str) -> str:
    normalized = value.strip().lower()
    if not USERNAME_PATTERN.fullmatch(normalized):
        raise ValueError("Username must be 3-64 characters using letters, numbers, ., _, or -")
    return normalized


def validate_password(value: str) -> str:
    if len(value) < 10 or len(value) > 128:
        raise ValueError("Password must contain between 10 and 128 characters")
    return value


def hash_password(password: str) -> str:
    validate_password(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS,
    )
    return "$".join(
        (
            PASSWORD_SCHEME,
            str(PASSWORD_ITERATIONS),
            base64.urlsafe_b64encode(salt).decode("ascii"),
            base64.urlsafe_b64encode(digest).decode("ascii"),
        )
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, iterations_text, salt_text, digest_text = encoded.split("$", 3)
        if scheme != PASSWORD_SCHEME:
            return False
        iterations = int(iterations_text)
        if iterations < 100_000 or iterations > 2_000_000:
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_text.encode("ascii"))
        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            iterations,
        )
        return hmac.compare_digest(actual, expected)
    except (TypeError, ValueError):
        return False


DUMMY_PASSWORD_HASH = hash_password("dummy-password-not-used")


def _usable_seed_password(value: str) -> bool:
    return bool(value and not value.startswith("replace_with_") and len(value) >= 10)


def seed_initial_users(db: Session, settings: Settings) -> None:
    seeds = (
        (
            settings.initial_admin_username,
            settings.initial_admin_full_name,
            settings.initial_admin_password,
            "admin",
            "INITIAL_ADMIN_PASSWORD",
        ),
        (
            settings.initial_employee_username,
            settings.initial_employee_full_name,
            settings.initial_employee_password,
            "pegawai",
            "INITIAL_EMPLOYEE_PASSWORD",
        ),
    )
    existing_count = len(db.scalars(select(User.id)).all())
    for username_value, full_name, password, role, password_variable in seeds:
        username = normalize_username(username_value)
        if db.scalar(select(User).where(User.username == username)) is not None:
            continue
        if not _usable_seed_password(password):
            if existing_count == 0:
                raise RuntimeError(
                    f"A strong {password_variable} is required for first startup"
                )
            logger.warning("Skipping missing initial %s account %s", role, username)
            continue
        db.add(
            User(
                username=username,
                full_name=full_name.strip() or username,
                password_hash=hash_password(password),
                role=role,
                is_active=True,
            )
        )
        db.flush()
        existing_count += 1
        logger.info("Created initial %s account %s", role, username)
    db.commit()
    active_admin = db.scalar(
        select(User).where(User.role == "admin", User.is_active.is_(True)).limit(1)
    )
    if active_admin is None:
        raise RuntimeError("At least one active admin account is required")


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def client_ip(connection: Request | WebSocket) -> str | None:
    peer = connection.client.host.strip() if connection.client and connection.client.host else ""
    candidate = peer
    try:
        peer_is_loopback = parse_ip_address(peer).is_loopback
    except ValueError:
        peer_is_loopback = False

    # Only trust proxy headers from a local reverse proxy such as Vite or nginx.
    if peer_is_loopback:
        forwarded = (connection.headers.get("x-forwarded-for") or "").split(",", 1)[0].strip()
        if forwarded:
            try:
                candidate = parse_ip_address(forwarded).compressed
            except ValueError:
                pass

    if not candidate:
        return None
    try:
        return parse_ip_address(candidate).compressed
    except ValueError:
        return candidate[:45]


def client_user_agent(connection: Request | WebSocket) -> str | None:
    value = (connection.headers.get("user-agent") or "").strip()
    return value[:512] or None


def create_auth_session(
    db: Session,
    user: User,
    *,
    hours: int,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> str:
    now = utc_now()
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= now))
    token = secrets.token_urlsafe(48)
    db.add(
        AuthSession(
            token_hash=token_digest(token),
            user_id=user.id,
            expires_at=now + timedelta(hours=hours),
            created_at=now,
            last_seen_at=now,
            ip_address=ip_address,
            user_agent=user_agent,
        )
    )
    db.commit()
    return token


def user_for_token(
    db: Session,
    token: str | None,
    *,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User | None:
    if not token:
        return None
    now = utc_now()
    auth_session = db.scalar(
        select(AuthSession)
        .where(
            AuthSession.token_hash == token_digest(token),
            AuthSession.expires_at > now,
        )
        .limit(1)
    )
    if auth_session is None:
        return None
    user = db.get(User, auth_session.user_id)
    if user is None or not user.is_active:
        return None

    last_seen = auth_session.last_seen_at or auth_session.created_at
    should_touch = last_seen is None or now - last_seen >= SESSION_TOUCH_INTERVAL
    metadata_changed = False
    if ip_address and auth_session.ip_address != ip_address:
        auth_session.ip_address = ip_address
        metadata_changed = True
    if user_agent and auth_session.user_agent != user_agent:
        auth_session.user_agent = user_agent
        metadata_changed = True
    if should_touch:
        auth_session.last_seen_at = now
    if should_touch or metadata_changed:
        db.commit()
    return user


def revoke_token(db: Session, token: str | None) -> None:
    if not token:
        return
    db.execute(delete(AuthSession).where(AuthSession.token_hash == token_digest(token)))
    db.commit()


def revoke_user_sessions(db: Session, user_id: int) -> None:
    db.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
    db.commit()


def get_current_user(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> User:
    settings: Settings = request.app.state.settings
    user = user_for_token(
        db,
        request.cookies.get(settings.auth_cookie_name),
        ip_address=client_ip(request),
        user_agent=client_user_agent(request),
    )
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return user


def require_admin(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    return user


def websocket_user(websocket: WebSocket) -> User | None:
    settings: Settings = websocket.app.state.settings
    db = SessionLocal()
    try:
        user = user_for_token(
            db,
            websocket.cookies.get(settings.auth_cookie_name),
            ip_address=client_ip(websocket),
            user_agent=client_user_agent(websocket),
        )
        if user is not None:
            db.expunge(user)
        return user
    finally:
        db.close()
