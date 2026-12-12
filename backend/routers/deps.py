import uuid
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

import db_models
from account_security import AMR_PASSKEY, is_recent_auth
from auth_utils import decode_access_token, verify_csrf_token
from config import ACCESS_COOKIE_NAME, ALLOWED_ORIGINS, CSRF_COOKIE_NAME, CSRF_HEADER_NAME, IS_PRODUCTION
from database import get_db


def _extract_bearer_token(request: Request) -> Optional[str]:
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        return None
    parts = auth_header.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    return None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> Optional[db_models.User]:
    """HttpOnly Cookie（優先）または Authorization Bearer ヘッダから現在のユーザーを取得する。"""
    token = request.cookies.get(ACCESS_COOKIE_NAME) or _extract_bearer_token(request)
    if not token:
        return None

    payload = decode_access_token(token)
    if payload is None:
        return None

    sub = payload.get("sub")
    token_tv = payload.get("tv")
    if not sub or token_tv is None:
        return None

    try:
        user_uuid = uuid.UUID(str(sub))
    except ValueError:
        return None

    user = db.query(db_models.User).filter(db_models.User.id == user_uuid).first()
    if user is None or not user.is_active:
        return None

    if int(token_tv) != int(user.token_version):
        return None

    # 再認証が必要な操作の判定用に、検証済みのトークン内容を保持する
    request.state.auth_payload = payload
    return user


def get_auth_payload(request: Request) -> Dict[str, Any]:
    return getattr(request.state, "auth_payload", None) or {}


REAUTH_REQUIRED_DETAIL = {
    "code": "reauth_required",
    "message": "セキュリティ保護のため、本人確認をもう一度行ってください。",
}


def require_current_user(
    current_user: Optional[db_models.User] = Depends(get_current_user),
) -> db_models.User:
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="認証が必要です",
        )
    return current_user


def require_csrf_if_cookie(request: Request) -> None:
    """
    Cookieベース認証による状態変更リクエストに対して Double Submit Cookie CSRF 検証を行う。
    Authorization Bearer ヘッダのみで認証する非ブラウザリクエストの場合はスキップする。
    """
    has_cookie_auth = bool(request.cookies.get(ACCESS_COOKIE_NAME))
    has_bearer_auth = bool(_extract_bearer_token(request))

    if has_cookie_auth:
        origin = request.headers.get("Origin", "").rstrip("/")
        if not origin:
            referer = request.headers.get("Referer")
            parsed_referer = urlsplit(referer) if referer else None
            if parsed_referer and parsed_referer.scheme and parsed_referer.netloc:
                origin = f"{parsed_referer.scheme}://{parsed_referer.netloc}"
        if (not origin and IS_PRODUCTION) or (origin and origin not in ALLOWED_ORIGINS):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="許可されていない Origin からのリクエストです",
            )

    if has_cookie_auth or not has_bearer_auth:
        cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME)
        header_csrf = request.headers.get(CSRF_HEADER_NAME)
        if not verify_csrf_token(cookie_csrf, header_csrf):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRFトークンが無効または不足しています",
            )


def require_recent_auth(
    request: Request,
    current_user: db_models.User = Depends(require_current_user),
) -> db_models.User:
    """パスキー追加・パスワード変更・退会などの重要操作用。直近の本人確認を必須にする。"""
    if not is_recent_auth(get_auth_payload(request)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=REAUTH_REQUIRED_DETAIL)
    return current_user


def require_recent_passkey_auth(
    request: Request,
    current_user: db_models.User = Depends(require_current_user),
) -> db_models.User:
    """パスワードログインの無効化用。直近にパスキーで本人確認していること（パスキーが使えることの確認）を必須にする。"""
    if not is_recent_auth(get_auth_payload(request), required_amr=AMR_PASSKEY):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "passkey_reauth_required",
                "message": "パスワードでのログインを無効にするには、パスキーで本人確認を行ってください。",
            },
        )
    return current_user
