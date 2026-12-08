from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import db_models
from auth_utils import (
    clear_auth_cookies,
    create_access_token,
    generate_csrf_token,
    get_password_hash,
    set_auth_cookies,
    set_csrf_cookie,
    verify_dummy_password,
    verify_password,
)
from database import get_db
from models import AuthResponse, UserCreate, UserLogin, UserOut
from rate_limiter import get_client_ip, login_guard, rate_limiter
from routers.deps import require_csrf_if_cookie, require_current_user
from security_logging import log_audit_event

router = APIRouter(prefix="/api", tags=["auth"])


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


@router.post("/login", response_model=AuthResponse)
def login(user: UserLogin, request: Request, response: Response, db: Session = Depends(get_db)):
    client_ip = _enforce_auth_rate_limit(request, "login")
    username = user.username.strip()

    locked, retry_after = login_guard.is_locked(username)
    if locked:
        log_audit_event("login", outcome="locked", client_ip=client_ip, username=username)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="連続してログインに失敗したため一時的にロックされています。しばらく待ってから再度お試しください。",
            headers={"Retry-After": str(retry_after)},
        )

    db_user = db.query(db_models.User).filter(db_models.User.username == username).first()
    if not db_user:
        # タイミング差を抑えるためダミー検証を実行
        verify_dummy_password(user.password)
        login_guard.record_failure(username)
        log_audit_event("login", outcome="failure", client_ip=client_ip, username=username, detail="user_not_found")
        raise HTTPException(status_code=401, detail="ユーザー名またはパスワードが正しくありません")

    if not verify_password(user.password, db_user.hashed_password) or not db_user.is_active:
        login_guard.record_failure(username)
        log_audit_event("login", outcome="failure", client_ip=client_ip, username=username, detail="invalid_credentials")
        raise HTTPException(status_code=401, detail="ユーザー名またはパスワードが正しくありません")

    login_guard.record_success(username)
    access_token = create_access_token(
        user_id=str(db_user.id),
        token_version=db_user.token_version,
        username=db_user.username,
    )
    csrf_token = generate_csrf_token()
    set_auth_cookies(response, access_token, csrf_token)

    log_audit_event("login", outcome="success", client_ip=client_ip, user_id=str(db_user.id), username=db_user.username)
    return AuthResponse(message="ログインしました", user=UserOut.model_validate(db_user))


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
    current_user: db_models.User = Depends(require_current_user),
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
