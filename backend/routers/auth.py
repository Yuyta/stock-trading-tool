from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import uuid

import db_models
from account_security import (
    AMR_PASSWORD,
    AMR_PASSWORD_RECOVERY,
    AMR_PASSWORD_TOTP,
    AMR_RECOVERY,
    consume_recovery_code,
    issue_session,
    remaining_recovery_codes,
    verify_user_totp,
)
from auth_utils import (
    clear_auth_cookies,
    create_mfa_token,
    decode_mfa_token,
    generate_csrf_token,
    get_password_hash,
    set_csrf_cookie,
    verify_dummy_password,
    verify_password,
)
from config import MFA_LOGIN_TOKEN_TTL_SECONDS
from database import get_db
from models import (
    LoginResponse,
    MfaLoginRequest,
    RecoveryLoginRequest,
    RecoveryLoginResponse,
    UserCreate,
    UserLogin,
    UserOut,
)
from rate_limiter import get_client_ip, login_guard, rate_limiter
from routers.deps import require_csrf_if_cookie, require_current_user, require_recent_auth
from security_logging import log_audit_event

router = APIRouter(prefix="/api", tags=["auth"])

PASSWORD_LOGIN_DISABLED_DETAIL = {
    "code": "password_login_disabled",
    "message": "このアカウントはパスワードでのログインを無効にしています。パスキーでログインしてください（パスキーを使えない場合はリカバリーコードでログインできます）。",
}
MFA_FAILED_DETAIL = "確認コードが正しくないか、有効期限が切れています。"


def _enforce_auth_rate_limit(request: Request, action: str) -> str:
    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(f"auth:{action}:{client_ip}", limit=10, window_seconds=60)
    if not allowed:
        log_audit_event(f"rate_limit_{action}", outcome="blocked", client_ip=client_ip)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="試行回数が上限に達しました。しばらく待ってから再度お試しください。",
            headers={"Retry-After": str(retry_after)},
        )
    return client_ip


@router.get("/csrf")
def get_csrf_token(response: Response):
    token = generate_csrf_token()
    set_csrf_cookie(response, token)
    return {"csrf_token": token}


@router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def signup(user: UserCreate, request: Request, db: Session = Depends(get_db)):
    client_ip = _enforce_auth_rate_limit(request, "signup")

    existing = db.query(db_models.User).filter(db_models.User.username == user.username).first()
    if existing:
        log_audit_event("signup", outcome="failure", client_ip=client_ip, username=user.username, detail="duplicate_username")
        raise HTTPException(status_code=400, detail="このユーザー名は既に使用されています")

    hashed_pwd = get_password_hash(user.password)
    new_user = db_models.User(
        username=user.username,
        hashed_password=hashed_pwd,
        token_version=1,
    )
    db.add(new_user)
    try:
        db.commit()
    except IntegrityError:
        # 同名ユーザーの同時登録（レースコンディション）で一意制約に違反した場合
        db.rollback()
        log_audit_event("signup", outcome="failure", client_ip=client_ip, username=user.username, detail="duplicate_username")
        raise HTTPException(status_code=400, detail="このユーザー名は既に使用されています")
    db.refresh(new_user)

    log_audit_event("signup", outcome="success", client_ip=client_ip, user_id=str(new_user.id), username=new_user.username)
    return new_user


def _raise_if_locked(key: str, client_ip: str, username: str) -> None:
    locked, retry_after = login_guard.is_locked(key)
    if locked:
        log_audit_event("login", outcome="locked", client_ip=client_ip, username=username)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="連続してログインに失敗したため一時的にロックされています。しばらく待ってから再度お試しください。",
            headers={"Retry-After": str(retry_after)},
        )


@router.post("/login", response_model=LoginResponse)
def login(user: UserLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    client_ip = _enforce_auth_rate_limit(request, "login")
    username = user.username.strip()

    _raise_if_locked(username, client_ip, username)

    db_user = db.query(db_models.User).filter(db_models.User.username == username).first()
    if not db_user:
        # タイミング差を抑えるためダミー検証を実行
        verify_dummy_password(user.password)
        login_guard.record_failure(username)
        log_audit_event("login", outcome="failure", client_ip=client_ip, username=username, detail="user_not_found")
        raise HTTPException(status_code=401, detail="ユーザー名またはパスワードが正しくありません")

    if not db_user.password_login_enabled:
        # パスキー専用アカウント。パスワードの正誤は検証・開示しない（漏えいパスワードの照合に使わせない）
        log_audit_event("login", outcome="blocked", client_ip=client_ip, username=username, detail="password_login_disabled")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=PASSWORD_LOGIN_DISABLED_DETAIL)

    if not verify_password(user.password, db_user.hashed_password) or not db_user.is_active:
        login_guard.record_failure(username)
        log_audit_event("login", outcome="failure", client_ip=client_ip, username=username, detail="invalid_credentials")
        raise HTTPException(status_code=401, detail="ユーザー名またはパスワードが正しくありません")

    if db_user.totp_enabled:
        # パスワードは正しい。二要素認証コードの入力を待つ（この時点ではセッションを発行しない）
        log_audit_event("login", outcome="mfa_pending", client_ip=client_ip, user_id=str(db_user.id), username=db_user.username)
        return LoginResponse(
            message="認証アプリの確認コードを入力してください",
            mfa_required=True,
            mfa_token=create_mfa_token(str(db_user.id), db_user.token_version, MFA_LOGIN_TOKEN_TTL_SECONDS),
        )

    login_guard.record_success(username)
    issue_session(response, db_user, AMR_PASSWORD)

    log_audit_event("login", outcome="success", client_ip=client_ip, user_id=str(db_user.id), username=db_user.username)
    return LoginResponse(message="ログインしました", user=UserOut.model_validate(db_user))


@router.post("/login/mfa", response_model=LoginResponse)
def login_mfa(body: MfaLoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    """パスワード確認後の2段階目。認証アプリのコード、またはリカバリーコードで完了する。"""
    client_ip = _enforce_auth_rate_limit(request, "login_mfa")

    payload = decode_mfa_token(body.mfa_token)
    if payload is None:
        raise HTTPException(status_code=401, detail="確認の有効期限が切れました。もう一度ログインしてください。")
    try:
        user_id = uuid.UUID(str(payload.get("sub")))
    except ValueError:
        raise HTTPException(status_code=401, detail="確認の有効期限が切れました。もう一度ログインしてください。")

    db_user = db.query(db_models.User).filter(db_models.User.id == user_id).first()
    if (
        db_user is None
        or not db_user.is_active
        or int(payload.get("tv", -1)) != int(db_user.token_version)
        or not db_user.password_login_enabled
        or not db_user.totp_enabled
    ):
        raise HTTPException(status_code=401, detail="確認の有効期限が切れました。もう一度ログインしてください。")

    guard_key = f"mfa:{db_user.id}"
    _raise_if_locked(guard_key, client_ip, db_user.username)

    if body.recovery_code:
        ok = consume_recovery_code(db, db_user, body.recovery_code)
        amr = AMR_PASSWORD_RECOVERY
    else:
        ok = verify_user_totp(db, db_user, body.code)
        amr = AMR_PASSWORD_TOTP
    if not ok:
        login_guard.record_failure(guard_key)
        log_audit_event("login_mfa", outcome="failure", client_ip=client_ip, user_id=str(db_user.id), username=db_user.username, detail=amr)
        raise HTTPException(status_code=401, detail=MFA_FAILED_DETAIL)

    login_guard.record_success(guard_key)
    login_guard.record_success(db_user.username)
    issue_session(response, db_user, amr)
    log_audit_event("login", outcome="success", client_ip=client_ip, user_id=str(db_user.id), username=db_user.username, detail=amr)
    message = "ログインしました"
    if amr == AMR_PASSWORD_RECOVERY:
        message = f"リカバリーコードでログインしました（残り {remaining_recovery_codes(db, db_user)} 個）"
    return LoginResponse(message=message, user=UserOut.model_validate(db_user))


@router.post("/login/recovery", response_model=RecoveryLoginResponse)
def login_recovery(body: RecoveryLoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    """パスキー専用アカウントで、すべての端末（パスキー）を失ったときの復旧ログイン。"""
    client_ip = _enforce_auth_rate_limit(request, "login_recovery")
    username = body.username.strip()
    _raise_if_locked(username, client_ip, username)

    db_user = db.query(db_models.User).filter(db_models.User.username == username).first()
    ok = bool(
        db_user is not None
        and db_user.is_active
        and not db_user.password_login_enabled
        and consume_recovery_code(db, db_user, body.recovery_code)
    )
    if not ok:
        login_guard.record_failure(username)
        log_audit_event("login_recovery", outcome="failure", client_ip=client_ip, username=username)
        raise HTTPException(status_code=401, detail="ユーザー名またはリカバリーコードが正しくありません")

    login_guard.record_success(username)
    issue_session(response, db_user, AMR_RECOVERY)
    remaining = remaining_recovery_codes(db, db_user)
    log_audit_event("login_recovery", outcome="success", client_ip=client_ip, user_id=str(db_user.id), username=db_user.username)
    return RecoveryLoginResponse(
        message=f"リカバリーコードでログインしました（残り {remaining} 個）。新しいパスキーを登録してください。",
        user=UserOut.model_validate(db_user),
        recovery_codes_remaining=remaining,
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    client_ip = get_client_ip(request)
    current_user.token_version += 1
    db.commit()
    clear_auth_cookies(response)

    log_audit_event("logout", outcome="success", client_ip=client_ip, user_id=str(current_user.id), username=current_user.username)
    return {"status": "success", "message": "ログアウトしました"}


@router.get("/me", response_model=UserOut)
def read_me(current_user: db_models.User = Depends(require_current_user)):
    return current_user


@router.delete("/user")
def delete_user(
    request: Request,
    response: Response,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_recent_auth),
    db: Session = Depends(get_db),
):
    client_ip = get_client_ip(request)
    user_id_str = str(current_user.id)
    username = current_user.username

    db.delete(current_user)
    db.commit()
    clear_auth_cookies(response)

    log_audit_event("user_withdraw", outcome="success", client_ip=client_ip, user_id=user_id_str, username=username)
    return {"status": "success", "message": "ユーザーアカウントと関連データを全て削除しました"}
