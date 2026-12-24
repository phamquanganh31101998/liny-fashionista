"""Đăng nhập bằng tên và mật khẩu. Không có đăng ký: tài khoản tạo bằng `make user`."""

import hashlib
import logging
import secrets
import threading
from datetime import UTC, datetime, timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Cookie, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, StringConstraints
from redis.exceptions import RedisError
from sqlalchemy import delete, func, select

from app.clients import get_redis
from app.config import get_settings
from app.db import Db
from app.models import LoginSession, User

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE = "session"
SESSION_LIFETIME = timedelta(days=90)
MAX_ATTEMPTS = 10
ATTEMPT_WINDOW = timedelta(minutes=15)

hasher = PasswordHasher()
# Mỗi lần kiểm tra mật khẩu tốn 64MB RAM. Giới hạn để nhiều người thử cùng lúc không làm hết RAM.
hashing = threading.BoundedSemaphore(2)
# Tên không tồn tại vẫn kiểm tra với hash này, để thời gian trả lời không lộ tên nào có thật.
UNKNOWN_USER_HASH = hasher.hash(secrets.token_hex())

SessionCookie = Annotated[str | None, Cookie(alias=COOKIE)]


class Credentials(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)  # không in mật khẩu ra terminal hay log

    username: Annotated[
        str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=50)
    ]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


def hash_token(token: str) -> str:
    """Database chỉ giữ hash, nên lộ bản sao lưu cũng không dùng được phiên nào."""
    return hashlib.sha256(token.encode()).hexdigest()


def password_matches(password_hash: str, password: str) -> bool:
    with hashing:
        try:
            return hasher.verify(password_hash, password)
        except VerifyMismatchError:
            return False


def count_attempt(username: str) -> str:
    """Đếm trước khi kiểm tra mật khẩu, để gửi nhiều yêu cầu cùng lúc cũng không vượt được.

    Đếm theo tên chứ không theo IP: đổi IP thì dễ, và sau proxy IP không đáng tin.
    """
    key = f"login:{hashlib.sha256(username.encode()).hexdigest()}"
    try:
        with get_redis().pipeline() as pipe:
            attempts, _ = pipe.incr(key).expire(key, ATTEMPT_WINDOW, nx=True).execute()
    except RedisError as exc:
        # Không đếm được thì không cho thử.
        log.exception("Không đếm được số lần đăng nhập")
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Chưa đăng nhập được, thử lại sau"
        ) from exc
    if attempts > MAX_ATTEMPTS:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Thử sai quá nhiều lần, đợi 15 phút rồi thử lại"
        )
    return key


@router.post("/login", status_code=status.HTTP_204_NO_CONTENT)
def login(credentials: Credentials, response: Response, db: Db) -> None:
    attempts_key = count_attempt(credentials.username)
    user = db.scalar(select(User).where(User.username == credentials.username))
    matches = password_matches(
        user.password_hash if user else UNKNOWN_USER_HASH, credentials.password
    )
    if user is None or not matches:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sai tên đăng nhập hoặc mật khẩu")

    token = secrets.token_urlsafe(32)
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= func.now()))
    db.add(
        LoginSession(
            token_hash=hash_token(token),
            user_id=user.id,
            expires_at=datetime.now(UTC) + SESSION_LIFETIME,
        )
    )
    db.commit()
    try:
        get_redis().delete(attempts_key)
    except RedisError:
        log.warning("Không xoá được bộ đếm đăng nhập", exc_info=True)
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="lax",
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, db: Db, session: SessionCookie = None) -> None:
    if session:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == hash_token(session)))
        db.commit()
    response.delete_cookie(COOKIE)


def require_user(db: Db, session: SessionCookie = None) -> User:
    user = session and db.scalar(
        select(User)
        .join(LoginSession)
        .where(LoginSession.token_hash == hash_token(session), LoginSession.expires_at > func.now())
    )
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Bạn cần đăng nhập")
    return user
