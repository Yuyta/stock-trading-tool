"""アカウント保護まわりの共通処理（セッション発行・二要素認証・リカバリーコード・状態取得）。

ログイン方法の組み合わせ（アカウント単位）:
- パスワードのみ（既定）
- パスワード + 認証アプリ（TOTP）… パスワードでログインする端末は必ず二要素になる
- パスキー … 端末の生体認証/PIN を伴うためそれ自体が二要素（user verification 必須）
- パスワードログイン無効（パスキー専用）… 最も強い構成。端末紛失時はリカバリーコードで復旧
"""

import base64
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import pyotp
import segno
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import Response
from sqlalchemy.orm import Session

import db_models
from auth_utils import create_access_token, generate_csrf_token, set_auth_cookies
from config import (
    MFA_ENCRYPTION_KEY_MATERIAL,
    MFA_ISSUER_NAME,
    RECOVERY_CODE_COUNT,
    REAUTH_MAX_AGE_SECONDS,
    TOTP_SETUP_TTL_SECONDS,
)

# 本人確認の方法（JWT の amr クレーム）
AMR_PASSWORD = "pwd"
AMR_PASSWORD_TOTP = "pwd+totp"
AMR_PASSWORD_RECOVERY = "pwd+recovery"
AMR_PASSKEY = "passkey"
AMR_RECOVERY = "recovery"

# 紛らわしい文字（0/O, 1/I/L）を除いた英数字
_RECOVERY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_TOTP_INTERVAL = 30


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_aware(dt: datetime) -> datetime:
    # SQLite はタイムゾーン情報を保持しないため UTC として扱う
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# セッション
# ---------------------------------------------------------------------------


def issue_session(
    response: Response,
    user: db_models.User,
    amr: Optional[str],
    auth_at: Optional[int] = None,
) -> None:
    """パスワード・パスキー・再認証で共通のセッション Cookie を発行する。"""
    access_token = create_access_token(
        user_id=str(user.id),
        token_version=user.token_version,
        username=user.username,
        auth_at=auth_at,
        amr=amr,
    )
    set_auth_cookies(response, access_token, generate_csrf_token())


def is_recent_auth(payload: Optional[Dict[str, Any]], required_amr: Optional[str] = None) -> bool:
    if not payload:
        return False
    auth_at = payload.get("auth_at")
    if not isinstance(auth_at, (int, float)):
        return False
    if time.time() - float(auth_at) > REAUTH_MAX_AGE_SECONDS:
        return False
    if required_amr and payload.get("amr") != required_amr:
        return False
    return True


def reauth_expires_at(payload: Optional[Dict[str, Any]]) -> Optional[datetime]:
    if not is_recent_auth(payload):
        return None
    return datetime.fromtimestamp(float(payload["auth_at"]) + REAUTH_MAX_AGE_SECONDS, tz=timezone.utc)


# ---------------------------------------------------------------------------
# TOTP（認証アプリ）
# ---------------------------------------------------------------------------


def _fernet() -> Fernet:
    key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"tradealgo-pro-mfa",
        info=b"totp-secret-v1",
    ).derive(MFA_ENCRYPTION_KEY_MATERIAL)
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_secret(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return None


def new_totp_secret() -> str:
    return pyotp.random_base32()  # 160 bit


def provisioning_uri(secret: str, username: str) -> str:
    return pyotp.TOTP(secret, interval=_TOTP_INTERVAL).provisioning_uri(name=username, issuer_name=MFA_ISSUER_NAME)


def qr_svg_data_uri(uri: str) -> str:
    return segno.make(uri, error="m").svg_data_uri(scale=5, border=2, dark="#0b0e14", light="#ffffff")


def _normalize_totp_code(code: Optional[str]) -> Optional[str]:
    if not code:
        return None
    cleaned = "".join(ch for ch in code if not ch.isspace())
    if len(cleaned) != 6 or not cleaned.isdigit():
        return None
    return cleaned


def match_totp_step(secret: str, code: Optional[str], last_step: Optional[int]) -> Optional[int]:
    """前後1ステップ（±30秒）まで許容して照合し、一致したステップ番号を返す。使用済みステップは拒否。"""
    normalized = _normalize_totp_code(code)
    if normalized is None:
        return None
    totp = pyotp.TOTP(secret, interval=_TOTP_INTERVAL)
    current = int(time.time() // _TOTP_INTERVAL)
    for step in (current - 1, current, current + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(totp.at(step * _TOTP_INTERVAL), normalized):
            return step
    return None


def verify_user_totp(db: Session, user: db_models.User, code: Optional[str]) -> bool:
    secret = decrypt_secret(user.totp_secret_enc)
    if not secret:
        return False
    step = match_totp_step(secret, code, user.totp_last_step)
    if step is None:
        return False
    user.totp_last_step = step
    db.commit()
    return True


def start_totp_setup(db: Session, user: db_models.User) -> Dict[str, str]:
    secret = new_totp_secret()
    user.totp_pending_secret_enc = encrypt_secret(secret)
    user.totp_pending_created_at = utcnow()
    db.commit()
    uri = provisioning_uri(secret, user.username)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": qr_svg_data_uri(uri)}


def pending_totp_secret(user: db_models.User) -> Optional[str]:
    if not user.totp_pending_secret_enc or not user.totp_pending_created_at:
        return None
    if utcnow() - as_aware(user.totp_pending_created_at) > timedelta(seconds=TOTP_SETUP_TTL_SECONDS):
        return None
    return decrypt_secret(user.totp_pending_secret_enc)


def activate_totp(db: Session, user: db_models.User, secret: str, step: int) -> None:
    user.totp_secret_enc = encrypt_secret(secret)
    user.totp_enabled_at = utcnow()
    user.totp_last_step = step
    user.totp_pending_secret_enc = None
    user.totp_pending_created_at = None


def clear_totp(user: db_models.User) -> None:
    user.totp_secret_enc = None
    user.totp_enabled_at = None
    user.totp_last_step = None
    user.totp_pending_secret_enc = None
    user.totp_pending_created_at = None


# ---------------------------------------------------------------------------
# リカバリーコード
# ---------------------------------------------------------------------------


def normalize_recovery_code(code: Optional[str]) -> str:
    if not code:
        return ""
    return "".join(ch for ch in code.upper() if ch.isalnum())


def hash_recovery_code(code: str) -> str:
    # 約50ビットの乱数なのでソルトなし SHA-256 で十分（総当たりはレート制限・ロックで防ぐ）
    return hashlib.sha256(normalize_recovery_code(code).encode("ascii")).hexdigest()


def _new_recovery_code() -> str:
    raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
    return f"{raw[:5]}-{raw[5:]}"


def replace_recovery_codes(db: Session, user: db_models.User) -> List[str]:
    """既存のリカバリーコードをすべて無効にし、新しいコードを発行する（平文は呼び出し元で1回だけ表示）。"""
    db.query(db_models.RecoveryCode).filter(db_models.RecoveryCode.user_id == user.id).delete(
        synchronize_session=False
    )
    codes = [_new_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]
    for code in codes:
        db.add(db_models.RecoveryCode(user_id=user.id, code_hash=hash_recovery_code(code)))
    return codes


def delete_recovery_codes(db: Session, user: db_models.User) -> None:
    db.query(db_models.RecoveryCode).filter(db_models.RecoveryCode.user_id == user.id).delete(
        synchronize_session=False
    )


def consume_recovery_code(db: Session, user: db_models.User, code: Optional[str]) -> bool:
    normalized = normalize_recovery_code(code)
    if len(normalized) != 10:
        return False
    code_hash = hash_recovery_code(normalized)
    row = (
        db.query(db_models.RecoveryCode)
        .filter(
            db_models.RecoveryCode.user_id == user.id,
            db_models.RecoveryCode.code_hash == code_hash,
            db_models.RecoveryCode.used_at.is_(None),
        )
        .first()
    )
    if row is None:
        return False
    # 同時使用を防ぐため「未使用なら使用済みにする」を1文で行う
    updated = (
        db.query(db_models.RecoveryCode)
        .filter(db_models.RecoveryCode.id == row.id, db_models.RecoveryCode.used_at.is_(None))
        .update({db_models.RecoveryCode.used_at: utcnow()}, synchronize_session=False)
    )
    db.commit()
    return updated == 1


def remaining_recovery_codes(db: Session, user: db_models.User) -> int:
    return (
        db.query(db_models.RecoveryCode)
        .filter(db_models.RecoveryCode.user_id == user.id, db_models.RecoveryCode.used_at.is_(None))
        .count()
    )


def recovery_codes_needed(user: db_models.User) -> bool:
    """リカバリーコードが意味を持つ構成か（二要素認証あり、またはパスキー専用）。"""
    return bool(user.totp_enabled or not user.password_login_enabled)


# ---------------------------------------------------------------------------
# 状態
# ---------------------------------------------------------------------------


def security_status(db: Session, user: db_models.User, payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    passkeys = list(user.passkeys)
    return {
        "password_login_enabled": bool(user.password_login_enabled),
        "totp_enabled": bool(user.totp_enabled),
        "totp_enabled_at": user.totp_enabled_at,
        "passkey_count": len(passkeys),
        "synced_passkey_count": sum(1 for p in passkeys if p.backed_up),
        "recovery_codes_remaining": remaining_recovery_codes(db, user),
        "reauth_expires_at": reauth_expires_at(payload),
        "last_auth_method": (payload or {}).get("amr"),
    }
