import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any

import bcrypt
import jwt
from fastapi import Response
from jwt import PyJWTError

from config import (
    ACCESS_COOKIE_NAME,
    ACCESS_TOKEN_EXPIRE_MINUTES,
    COOKIE_SAMESITE,
    COOKIE_SECURE,
    CSRF_COOKIE_NAME,
    JWT_ALGORITHM,
    JWT_SECRET,
)

# ユーザーが存在しない場合でもタイミング差を減らすためのダミーハッシュ
DUMMY_PASSWORD_HASH = bcrypt.hashpw(b"dummy-timing-guard-password", bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except ValueError:
        return False


def verify_dummy_password(plain_password: str) -> None:
    try:
        bcrypt.checkpw(plain_password.encode("utf-8"), DUMMY_PASSWORD_HASH.encode("utf-8"))
    except ValueError:
        pass


def get_password_hash(password: str) -> str:
    password_bytes = password.encode("utf-8")
    if len(password_bytes) > 72:
        raise ValueError("パスワードはUTF-8で72バイト以内にしてください")
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode("utf-8")


def create_access_token(
    user_id: str,
    token_version: int,
    username: Optional[str] = None,
    expires_delta: Optional[timedelta] = None,
    auth_at: Optional[int] = None,
    amr: Optional[str] = None,
) -> str:
    """セッション用アクセストークン。

    auth_at: 最後に本人確認（ログイン・再認証）した時刻（UNIX 秒）。重要操作の可否判定に使う。
    amr: 本人確認の方法（pwd / pwd+totp / pwd+recovery / passkey / recovery）。
    """
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta if expires_delta else timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode: Dict[str, Any] = {
        "sub": str(user_id),
        "tv": int(token_version),
        "jti": str(uuid.uuid4()),
        "type": "access",
        "iat": now,
        "exp": expire,
    }
    if username:
        to_encode["usr"] = username
    to_encode["auth_at"] = int(auth_at if auth_at is not None else now.timestamp())
    if amr:
        to_encode["amr"] = amr
    return jwt.encode(to_encode, JWT_SECRET, algorithm=JWT_ALGORITHM)


def create_mfa_token(user_id: str, token_version: int, ttl_seconds: int) -> str:
    """パスワード確認済み・二要素認証待ちを表す短命トークン（セッションとしては使えない）。"""
    now = datetime.now(timezone.utc)
    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "tv": int(token_version),
        "jti": str(uuid.uuid4()),
        "type": "mfa",
        "iat": now,
        "exp": now + timedelta(seconds=ttl_seconds),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_mfa_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "sub", "tv", "type"]},
        )
    except PyJWTError:
        return None
    if payload.get("type") != "mfa":
        return None
    return payload


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["exp", "sub", "tv", "type"]},
        )
        if payload.get("type") != "access":
            return None
        return payload
    except PyJWTError:
        return None


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def verify_csrf_token(cookie_token: Optional[str], header_token: Optional[str]) -> bool:
    if not cookie_token or not header_token:
        return False
    return hmac.compare_digest(cookie_token, header_token)


def set_auth_cookies(response: Response, access_token: str, csrf_token: str) -> None:
    max_age = ACCESS_TOKEN_EXPIRE_MINUTES * 60
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        max_age=max_age,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=max_age,
        httponly=False,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )


def set_csrf_cookie(response: Response, csrf_token: str) -> None:
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        httponly=False,
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
        path="/",
    )


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(
        key=ACCESS_COOKIE_NAME,
        path="/",
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
    )
    response.delete_cookie(
        key=CSRF_COOKIE_NAME,
        path="/",
        secure=COOKIE_SECURE,
        samesite=COOKIE_SAMESITE,
    )
