"""パスキー（WebAuthn）による登録・ログイン・管理 API。

- 登録（options / verify）はログイン済みユーザーのみ。1ユーザーにつき複数のパスキーを登録できる。
- ログイン（options / verify）は discoverable credential（ユーザー名入力不要）で行い、
  成功時はパスワードログインと同じセッション Cookie を発行する。
- user verification（端末の生体認証/PIN）を必須にしている。パスキーは「端末の所持 + 生体認証/PIN」の
  二要素になるため、パスキーでのログインには追加の確認コードを求めない。
- パスキーの追加・削除は直近の本人確認（再認証）を必須にする。再認証にもパスキーを使える（/reauth）。
- チャレンジはサーバー側（DB）に保存し、短時間で失効・検証時に削除する（使い捨て）。
"""

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url, options_to_json_dict
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

import db_models
from account_security import AMR_PASSKEY, issue_session
from config import (
    WEBAUTHN_CHALLENGE_TTL_SECONDS,
    WEBAUTHN_ENABLED,
    WEBAUTHN_MAX_CREDENTIALS_PER_USER,
    WEBAUTHN_ORIGINS,
    WEBAUTHN_RP_ID,
    WEBAUTHN_RP_NAME,
)
from database import get_db
from models import (
    AuthResponse,
    PasskeyAuthenticationVerify,
    PasskeyOptionsResponse,
    PasskeyOut,
    PasskeyRegistrationVerify,
    PasskeyRename,
    UserOut,
)
from rate_limiter import get_client_ip, rate_limiter
from routers.deps import require_csrf_if_cookie, require_current_user, require_recent_auth
from security_logging import log_audit_event

router = APIRouter(prefix="/api/passkeys", tags=["passkeys"])

PURPOSE_REGISTRATION = "registration"
PURPOSE_AUTHENTICATION = "authentication"
PURPOSE_REAUTHENTICATION = "reauthentication"
DEFAULT_PASSKEY_NAME = "パスキー"
LOGIN_FAILED_DETAIL = "パスキーでログインできませんでした。登録済みのパスキーかご確認ください。"
_KNOWN_TRANSPORTS = {t.value for t in AuthenticatorTransport}


def _require_enabled() -> None:
    if not WEBAUTHN_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="パスキー機能は現在利用できません（サーバー設定が未完了です）",
        )


def _enforce_rate_limit(request: Request, action: str, limit: int = 10) -> str:
    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(
        f"passkey:{action}:{client_ip}", limit=limit, window_seconds=60
    )
    if not allowed:
        log_audit_event(f"rate_limit_passkey_{action}", outcome="blocked", client_ip=client_ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="試行回数が上限に達しました。しばらく待ってから再度お試しください。",
            headers={"Retry-After": str(retry_after)},
        )
    return client_ip


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware(dt: datetime) -> datetime:
    # SQLite はタイムゾーン情報を保持しないため UTC として扱う
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _parse_transports(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    try:
        values = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(values, list):
        return []
    return [v for v in values if isinstance(v, str) and v in _KNOWN_TRANSPORTS]


def _to_passkey_out(cred: db_models.WebAuthnCredential) -> PasskeyOut:
    return PasskeyOut(
        id=cred.id,
        name=cred.name,
        created_at=cred.created_at,
        last_used_at=cred.last_used_at,
        backed_up=bool(cred.backed_up),
        transports=_parse_transports(cred.transports),
    )


def _store_challenge(db: Session, challenge: bytes, purpose: str, user_id: Optional[uuid.UUID]) -> uuid.UUID:
    now = _utcnow()
    # 失効済みチャレンジを掃除してテーブルの肥大化を防ぐ
    db.query(db_models.WebAuthnChallenge).filter(db_models.WebAuthnChallenge.expires_at < now).delete(
        synchronize_session=False
    )
    row = db_models.WebAuthnChallenge(
        challenge=bytes_to_base64url(challenge),
        purpose=purpose,
        user_id=user_id,
        expires_at=now + timedelta(seconds=WEBAUTHN_CHALLENGE_TTL_SECONDS),
    )
    db.add(row)
    db.commit()
    return row.id


def _consume_challenge(
    db: Session, challenge_id: uuid.UUID, purpose: str, user_id: Optional[uuid.UUID]
) -> Optional[bytes]:
    """チャレンジを取り出して即削除する（成功・失敗を問わず再利用不可）。無効なら None。"""
    row = db.query(db_models.WebAuthnChallenge).filter(db_models.WebAuthnChallenge.id == challenge_id).first()
    if row is None:
        return None
    challenge = row.challenge
    row_purpose = row.purpose
    row_user_id = row.user_id
    expires_at = _as_aware(row.expires_at)

    deleted = (
        db.query(db_models.WebAuthnChallenge)
        .filter(db_models.WebAuthnChallenge.id == challenge_id)
        .delete(synchronize_session=False)
    )
    db.commit()
    # 同時リクエストで既に消費されていた場合は無効
    if deleted != 1:
        return None
    if row_purpose != purpose or row_user_id != user_id or expires_at < _utcnow():
        return None
    return base64url_to_bytes(challenge)


def _creation_timeout_ms() -> int:
    return WEBAUTHN_CHALLENGE_TTL_SECONDS * 1000


# ---------------------------------------------------------------------------
# 登録（ログイン済みユーザー）
# ---------------------------------------------------------------------------


@router.post("/register/options", response_model=PasskeyOptionsResponse)
def registration_options(
    request: Request,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_recent_auth),
    db: Session = Depends(get_db),
):
    _require_enabled()
    _enforce_rate_limit(request, "register")

    existing = current_user.passkeys
    if len(existing) >= WEBAUTHN_MAX_CREDENTIALS_PER_USER:
        raise HTTPException(
            status_code=400,
            detail=f"登録できるパスキーは最大 {WEBAUTHN_MAX_CREDENTIALS_PER_USER} 件です。不要なパスキーを削除してください。",
        )

    exclude = [
        PublicKeyCredentialDescriptor(
            id=base64url_to_bytes(cred.credential_id),
            transports=[AuthenticatorTransport(t) for t in _parse_transports(cred.transports)] or None,
        )
        for cred in existing
    ]

    options = generate_registration_options(
        rp_id=WEBAUTHN_RP_ID,
        rp_name=WEBAUTHN_RP_NAME,
        user_id=current_user.id.bytes,
        user_name=current_user.username,
        user_display_name=current_user.username,
        timeout=_creation_timeout_ms(),
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=exclude,
    )
    challenge_id = _store_challenge(db, options.challenge, PURPOSE_REGISTRATION, current_user.id)
    return PasskeyOptionsResponse(challenge_id=challenge_id, options=options_to_json_dict(options))


@router.post("/register/verify", response_model=PasskeyOut, status_code=status.HTTP_201_CREATED)
def registration_verify(
    body: PasskeyRegistrationVerify,
    request: Request,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    _require_enabled()
    client_ip = _enforce_rate_limit(request, "register")

    expected_challenge = _consume_challenge(db, body.challenge_id, PURPOSE_REGISTRATION, current_user.id)
    if expected_challenge is None:
        log_audit_event(
            "passkey_register", outcome="failure", client_ip=client_ip,
            user_id=str(current_user.id), username=current_user.username, detail="invalid_challenge",
        )
        raise HTTPException(status_code=400, detail="登録の有効期限が切れました。もう一度お試しください。")

    try:
        verification = verify_registration_response(
            credential=body.credential,
            expected_challenge=expected_challenge,
            expected_rp_id=WEBAUTHN_RP_ID,
            expected_origin=WEBAUTHN_ORIGINS,
            require_user_verification=True,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError) as exc:
        log_audit_event(
            "passkey_register", outcome="failure", client_ip=client_ip,
            user_id=str(current_user.id), username=current_user.username, detail=type(exc).__name__,
        )
        raise HTTPException(status_code=400, detail="パスキーを検証できませんでした。もう一度お試しください。")

    if len(current_user.passkeys) >= WEBAUTHN_MAX_CREDENTIALS_PER_USER:
        raise HTTPException(status_code=400, detail="登録できるパスキーの上限に達しています。")

    raw_transports = body.credential.get("response", {}).get("transports") if isinstance(body.credential.get("response"), dict) else None
    transports = [t for t in (raw_transports or []) if isinstance(t, str) and t in _KNOWN_TRANSPORTS]

    credential = db_models.WebAuthnCredential(
        user_id=current_user.id,
        credential_id=bytes_to_base64url(verification.credential_id),
        public_key=verification.credential_public_key,
        sign_count=verification.sign_count,
        transports=json.dumps(transports),
        name=body.name or DEFAULT_PASSKEY_NAME,
        aaguid=verification.aaguid,
        backed_up=bool(verification.credential_backed_up),
    )
    db.add(credential)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="このパスキーは既に登録されています。")
    db.refresh(credential)

    log_audit_event(
        "passkey_register", outcome="success", client_ip=client_ip,
        user_id=str(current_user.id), username=current_user.username, detail=f"credential={credential.id}",
    )
    return _to_passkey_out(credential)


# ---------------------------------------------------------------------------
# 管理（一覧・名前変更・削除）
# ---------------------------------------------------------------------------


@router.get("", response_model=List[PasskeyOut])
def list_passkeys(current_user: db_models.User = Depends(require_current_user)):
    return [_to_passkey_out(cred) for cred in current_user.passkeys]


def _get_own_passkey(db: Session, user: db_models.User, passkey_id: uuid.UUID) -> db_models.WebAuthnCredential:
    cred = (
        db.query(db_models.WebAuthnCredential)
        .filter(db_models.WebAuthnCredential.id == passkey_id, db_models.WebAuthnCredential.user_id == user.id)
        .first()
    )
    if cred is None:
        raise HTTPException(status_code=404, detail="パスキーが見つかりません")
    return cred


@router.patch("/{passkey_id}", response_model=PasskeyOut)
def rename_passkey(
    passkey_id: uuid.UUID,
    body: PasskeyRename,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    cred = _get_own_passkey(db, current_user, passkey_id)
    cred.name = body.name
    db.commit()
    db.refresh(cred)
    return _to_passkey_out(cred)


@router.delete("/{passkey_id}")
def delete_passkey(
    passkey_id: uuid.UUID,
    request: Request,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_recent_auth),
    db: Session = Depends(get_db),
):
    cred = _get_own_passkey(db, current_user, passkey_id)
    if not current_user.password_login_enabled and len(current_user.passkeys) <= 1:
        raise HTTPException(
            status_code=400,
            detail="パスワードでのログインを無効にしているため、最後のパスキーは削除できません。先に別のパスキーを追加するか、パスワードを設定してください。",
        )
    db.delete(cred)
    db.commit()
    log_audit_event(
        "passkey_delete", outcome="success", client_ip=get_client_ip(request),
        user_id=str(current_user.id), username=current_user.username, detail=f"credential={passkey_id}",
    )
    return {"status": "success", "message": "パスキーを削除しました"}


# ---------------------------------------------------------------------------
# ログイン（未ログインユーザー）・再認証（ログイン済みユーザー）
# ---------------------------------------------------------------------------


def _verify_assertion(
    db: Session,
    body: PasskeyAuthenticationVerify,
    purpose: str,
    client_ip: str,
    expected_user: Optional[db_models.User] = None,
) -> db_models.User:
    """署名・Origin・RP ID・UV・サインカウンタ・userHandle を検証し、パスキーの持ち主を返す。"""
    event = "passkey_login" if purpose == PURPOSE_AUTHENTICATION else "passkey_reauth"

    def fail(detail: str, user: Optional[db_models.User] = None) -> HTTPException:
        log_audit_event(
            event, outcome="failure", client_ip=client_ip,
            user_id=str(user.id) if user else None, username=user.username if user else None, detail=detail,
        )
        return HTTPException(status_code=401, detail=LOGIN_FAILED_DETAIL)

    expected_challenge = _consume_challenge(
        db, body.challenge_id, purpose, expected_user.id if expected_user else None
    )
    if expected_challenge is None:
        log_audit_event(event, outcome="failure", client_ip=client_ip, detail="invalid_challenge")
        raise HTTPException(status_code=400, detail="有効期限が切れました。もう一度お試しください。")

    credential_id = body.credential.get("id") or body.credential.get("rawId")
    if not isinstance(credential_id, str) or not credential_id or len(credential_id) > 1024:
        raise fail("missing_credential_id")

    cred = (
        db.query(db_models.WebAuthnCredential)
        .filter(db_models.WebAuthnCredential.credential_id == credential_id)
        .first()
    )
    if cred is None:
        raise fail("unknown_credential")
    user = cred.user
    if user is None or not user.is_active:
        raise fail("inactive_user", user)
    if expected_user is not None and user.id != expected_user.id:
        raise fail("credential_of_other_user", expected_user)

    # userHandle が返る場合は登録時の user.id と一致することを確認する
    response_part = body.credential.get("response")
    user_handle = response_part.get("userHandle") if isinstance(response_part, dict) else None
    if user_handle:
        try:
            if base64url_to_bytes(user_handle) != user.id.bytes:
                raise fail("user_handle_mismatch", user)
        except (ValueError, TypeError):
            raise fail("invalid_user_handle", user)

    try:
        verification = verify_authentication_response(
            credential=body.credential,
            expected_challenge=expected_challenge,
            expected_rp_id=WEBAUTHN_RP_ID,
            expected_origin=WEBAUTHN_ORIGINS,
            credential_public_key=cred.public_key,
            credential_current_sign_count=int(cred.sign_count or 0),
            require_user_verification=True,
        )
    except (WebAuthnException, ValueError, KeyError, TypeError) as exc:
        raise fail(type(exc).__name__, user)

    cred.sign_count = verification.new_sign_count
    cred.backed_up = bool(verification.credential_backed_up)
    cred.last_used_at = _utcnow()
    db.commit()
    log_audit_event(
        event, outcome="success", client_ip=client_ip,
        user_id=str(user.id), username=user.username, detail=f"credential={cred.id}",
    )
    return user


@router.post("/login/options", response_model=PasskeyOptionsResponse)
def authentication_options(request: Request, db: Session = Depends(get_db)):
    _require_enabled()
    _enforce_rate_limit(request, "login")

    # allow_credentials を空にして discoverable credential（ユーザー名入力不要・同期パスキー・QR 連携）で認証する
    options = generate_authentication_options(
        rp_id=WEBAUTHN_RP_ID,
        timeout=_creation_timeout_ms(),
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    challenge_id = _store_challenge(db, options.challenge, PURPOSE_AUTHENTICATION, None)
    return PasskeyOptionsResponse(challenge_id=challenge_id, options=options_to_json_dict(options))


@router.post("/login/verify", response_model=AuthResponse)
def authentication_verify(
    body: PasskeyAuthenticationVerify,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    _require_enabled()
    client_ip = _enforce_rate_limit(request, "login")
    user = _verify_assertion(db, body, PURPOSE_AUTHENTICATION, client_ip)
    issue_session(response, user, AMR_PASSKEY)
    return AuthResponse(message="パスキーでログインしました", user=UserOut.model_validate(user))


@router.post("/reauth/options", response_model=PasskeyOptionsResponse)
def reauthentication_options(
    request: Request,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    """重要操作の前の本人確認用。このユーザーのパスキーだけを候補にする。"""
    _require_enabled()
    _enforce_rate_limit(request, "reauth")
    if not current_user.passkeys:
        raise HTTPException(status_code=400, detail="登録済みのパスキーがありません。")
    options = generate_authentication_options(
        rp_id=WEBAUTHN_RP_ID,
        timeout=_creation_timeout_ms(),
        allow_credentials=[
            PublicKeyCredentialDescriptor(
                id=base64url_to_bytes(cred.credential_id),
                transports=[AuthenticatorTransport(t) for t in _parse_transports(cred.transports)] or None,
            )
            for cred in current_user.passkeys
        ],
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    challenge_id = _store_challenge(db, options.challenge, PURPOSE_REAUTHENTICATION, current_user.id)
    return PasskeyOptionsResponse(challenge_id=challenge_id, options=options_to_json_dict(options))


@router.post("/reauth/verify", response_model=AuthResponse)
def reauthentication_verify(
    body: PasskeyAuthenticationVerify,
    request: Request,
    response: Response,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    _require_enabled()
    client_ip = _enforce_rate_limit(request, "reauth")
    user = _verify_assertion(db, body, PURPOSE_REAUTHENTICATION, client_ip, expected_user=current_user)
    issue_session(response, user, AMR_PASSKEY)
    return AuthResponse(message="本人確認が完了しました", user=UserOut.model_validate(user))
