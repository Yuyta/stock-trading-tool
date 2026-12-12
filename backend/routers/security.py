"""アカウントのセキュリティ設定 API（再認証・パスワード・二要素認証・リカバリーコード）。

重要操作はすべて「直近 REAUTH_MAX_AGE_SECONDS 秒以内の本人確認」を必須にする。
セッション Cookie を盗まれても、パスキーの追加・パスワード変更・二要素認証の解除などで
アカウントを乗っ取り続けることはできない。
"""

import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

import db_models
from account_security import (
    AMR_PASSWORD,
    AMR_PASSWORD_RECOVERY,
    AMR_PASSWORD_TOTP,
    activate_totp,
    clear_totp,
    consume_recovery_code,
    delete_recovery_codes,
    issue_session,
    match_totp_step,
    pending_totp_secret,
    recovery_codes_needed,
    replace_recovery_codes,
    security_status,
    start_totp_setup,
    verify_user_totp,
)
from auth_utils import get_password_hash, verify_password
from database import get_db
from models import (
    PasswordSetRequest,
    ReauthPasswordRequest,
    RecoveryCodesResponse,
    SecurityStatus,
    TotpEnableRequest,
    TotpSetupResponse,
)
from rate_limiter import get_client_ip, login_guard, rate_limiter
from routers.deps import (
    get_auth_payload,
    require_csrf_if_cookie,
    require_current_user,
    require_recent_auth,
    require_recent_passkey_auth,
)
from security_logging import log_audit_event

router = APIRouter(prefix="/api/security", tags=["security"])


def _enforce_rate_limit(request: Request, action: str) -> str:
    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(f"security:{action}:{client_ip}", limit=10, window_seconds=60)
    if not allowed:
        log_audit_event(f"rate_limit_security_{action}", outcome="blocked", client_ip=client_ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="試行回数が上限に達しました。しばらく待ってから再度お試しください。",
            headers={"Retry-After": str(retry_after)},
        )
    return client_ip


def _status(db: Session, user: db_models.User, payload) -> SecurityStatus:
    return SecurityStatus(**security_status(db, user, payload))


def _rotate_session(response: Response, user: db_models.User, request: Request) -> dict:
    """token_version を上げて他の端末のセッションを無効化し、この端末のセッションだけ再発行する。"""
    payload = get_auth_payload(request)
    user.token_version += 1
    issue_session(response, user, payload.get("amr"), auth_at=payload.get("auth_at"))
    # 再発行したトークンの内容で状態を返す
    return {**payload, "tv": user.token_version}


@router.get("", response_model=SecurityStatus)
def get_security_status(
    request: Request,
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    return _status(db, current_user, get_auth_payload(request))


@router.post("/reauth/password", response_model=SecurityStatus)
def reauth_with_password(
    body: ReauthPasswordRequest,
    request: Request,
    response: Response,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    """パスワード（＋二要素認証が有効なら確認コード）で本人確認をやり直す。"""
    client_ip = _enforce_rate_limit(request, "reauth")
    if not current_user.password_login_enabled:
        raise HTTPException(status_code=400, detail="パスワードでのログインを無効にしているため、パスキーで本人確認してください。")

    guard_key = f"reauth:{current_user.id}"
    locked, retry_after = login_guard.is_locked(guard_key)
    if locked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="連続して失敗したため一時的にロックされています。しばらく待ってから再度お試しください。",
            headers={"Retry-After": str(retry_after)},
        )

    def fail(detail: str, message: str) -> HTTPException:
        login_guard.record_failure(guard_key)
        log_audit_event("reauth", outcome="failure", client_ip=client_ip, user_id=str(current_user.id), username=current_user.username, detail=detail)
        return HTTPException(status_code=401, detail=message)

    if not verify_password(body.password, current_user.hashed_password):
        raise fail("invalid_password", "パスワードが正しくありません")

    amr = AMR_PASSWORD
    if current_user.totp_enabled:
        if body.recovery_code:
            if not consume_recovery_code(db, current_user, body.recovery_code):
                raise fail("invalid_recovery_code", "リカバリーコードが正しくありません")
            amr = AMR_PASSWORD_RECOVERY
        else:
            if not verify_user_totp(db, current_user, body.code):
                raise fail("invalid_totp", "認証アプリの確認コードが正しくありません")
            amr = AMR_PASSWORD_TOTP

    login_guard.record_success(guard_key)
    issue_session(response, current_user, amr)
    log_audit_event("reauth", outcome="success", client_ip=client_ip, user_id=str(current_user.id), username=current_user.username, detail=amr)
    db.refresh(current_user)
    return _status(db, current_user, {"auth_at": int(time.time()), "amr": amr})


@router.post("/password", response_model=SecurityStatus)
def set_password(
    body: PasswordSetRequest,
    request: Request,
    response: Response,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_recent_auth),
    db: Session = Depends(get_db),
):
    """パスワードを変更する。パスワードログインが無効なら、新しいパスワードを設定して再び有効にする。
    他の端末のセッションはすべてログアウトされる。"""
    client_ip = _enforce_rate_limit(request, "password")
    re_enabled = not current_user.password_login_enabled
    current_user.hashed_password = get_password_hash(body.new_password)
    current_user.password_login_enabled = True
    payload = _rotate_session(response, current_user, request)
    if not recovery_codes_needed(current_user):
        delete_recovery_codes(db, current_user)
    db.commit()
    db.refresh(current_user)
    log_audit_event(
        "password_login_enable" if re_enabled else "password_change",
        outcome="success", client_ip=client_ip, user_id=str(current_user.id), username=current_user.username,
    )
    return _status(db, current_user, payload)


@router.post("/password-login/disable", response_model=RecoveryCodesResponse)
def disable_password_login(
    request: Request,
    response: Response,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_recent_passkey_auth),
    db: Session = Depends(get_db),
):
    """パスワードでのログインを無効にしてパスキー専用にする（最も強い構成）。
    端末紛失に備えてリカバリーコードを発行し、他の端末のセッション（パスワードでログイン中のものを含む）は無効にする。"""
    client_ip = _enforce_rate_limit(request, "password_disable")
    if not current_user.password_login_enabled:
        raise HTTPException(status_code=400, detail="パスワードでのログインは既に無効です。")
    if len(current_user.passkeys) == 0:
        raise HTTPException(status_code=400, detail="パスキーを登録してから無効にしてください。")

    current_user.password_login_enabled = False
    codes = replace_recovery_codes(db, current_user)
    payload = _rotate_session(response, current_user, request)
    db.commit()
    db.refresh(current_user)
    log_audit_event("password_login_disable", outcome="success", client_ip=client_ip, user_id=str(current_user.id), username=current_user.username)
    return RecoveryCodesResponse(recovery_codes=codes, status=_status(db, current_user, payload))


@router.post("/totp/setup", response_model=TotpSetupResponse)
def totp_setup(
    request: Request,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_recent_auth),
    db: Session = Depends(get_db),
):
    _enforce_rate_limit(request, "totp")
    if current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="二要素認証は既に有効です。")
    return TotpSetupResponse(**start_totp_setup(db, current_user))


@router.post("/totp/enable", response_model=RecoveryCodesResponse)
def totp_enable(
    body: TotpEnableRequest,
    request: Request,
    response: Response,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_recent_auth),
    db: Session = Depends(get_db),
):
    """認証アプリに表示されたコードを確認して二要素認証を有効にする。
    以後パスワードでのログインには確認コードが必要になり、他の端末のセッションは無効になる。"""
    client_ip = _enforce_rate_limit(request, "totp")
    if current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="二要素認証は既に有効です。")
    secret = pending_totp_secret(current_user)
    if not secret:
        raise HTTPException(status_code=400, detail="設定の有効期限が切れました。もう一度 QR コードの表示からやり直してください。")
    step = match_totp_step(secret, body.code, None)
    if step is None:
        raise HTTPException(status_code=400, detail="確認コードが正しくありません。認証アプリに表示されている6桁の数字を入力してください。")

    activate_totp(db, current_user, secret, step)
    codes = replace_recovery_codes(db, current_user)
    payload = _rotate_session(response, current_user, request)
    db.commit()
    db.refresh(current_user)
    log_audit_event("totp_enable", outcome="success", client_ip=client_ip, user_id=str(current_user.id), username=current_user.username)
    return RecoveryCodesResponse(recovery_codes=codes, status=_status(db, current_user, payload))


@router.delete("/totp", response_model=SecurityStatus)
def totp_disable(
    request: Request,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_recent_auth),
    db: Session = Depends(get_db),
):
    client_ip = _enforce_rate_limit(request, "totp")
    if not current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="二要素認証は有効になっていません。")
    clear_totp(current_user)
    if not recovery_codes_needed(current_user):
        delete_recovery_codes(db, current_user)
    db.commit()
    db.refresh(current_user)
    log_audit_event("totp_disable", outcome="success", client_ip=client_ip, user_id=str(current_user.id), username=current_user.username)
    return _status(db, current_user, get_auth_payload(request))


@router.post("/recovery-codes", response_model=RecoveryCodesResponse)
def regenerate_recovery_codes(
    request: Request,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_recent_auth),
    db: Session = Depends(get_db),
):
    client_ip = _enforce_rate_limit(request, "recovery_codes")
    if not recovery_codes_needed(current_user):
        raise HTTPException(
            status_code=400,
            detail="リカバリーコードは、二要素認証を有効にしているか、パスワードでのログインを無効にしている場合に使えます。",
        )
    codes = replace_recovery_codes(db, current_user)
    db.commit()
    log_audit_event("recovery_codes_regenerate", outcome="success", client_ip=client_ip, user_id=str(current_user.id), username=current_user.username)
    return RecoveryCodesResponse(recovery_codes=codes, status=_status(db, current_user, get_auth_payload(request)))
