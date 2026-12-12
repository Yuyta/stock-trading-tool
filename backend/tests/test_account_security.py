"""アカウント保護（再認証・二要素認証・リカバリーコード・パスワードログイン無効化）のテスト。

複数端末の利用を想定し、「パスワードでしか使っていない端末」と「パスキーで使っている端末」が
混在するケースを、別々の Cookie を持つクライアントで再現している。
"""

import time

import pyotp
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import db_models
from auth_utils import create_access_token
from database import Base, get_db
from main import app
from rate_limiter import login_guard, rate_limiter
from soft_authenticator import SoftAuthenticator

PASSWORD = "Password123"
NEW_PASSWORD = "NewPassword456"


@pytest.fixture()
def env():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    rate_limiter.reset()
    login_guard.reset()

    def new_client() -> TestClient:
        return TestClient(app)

    with TestClient(app) as client:
        yield client, TestingSessionLocal, new_client

    app.dependency_overrides.clear()
    rate_limiter.reset()
    login_guard.reset()
    Base.metadata.drop_all(bind=engine)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def csrf(client: TestClient) -> dict:
    return {"X-CSRF-Token": client.cookies.get("csrf_token")}


def signup_and_login(client: TestClient, username: str = "alice", password: str = PASSWORD) -> None:
    client.cookies.clear()
    assert client.post("/api/signup", json={"username": username, "password": password}).status_code == 201
    resp = client.post("/api/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    assert resp.json()["mfa_required"] is False


def totp_code(secret: str, step_offset: int = 0) -> str:
    return pyotp.TOTP(secret).at(time.time() + step_offset * 30)


def enable_totp(client: TestClient) -> tuple[str, list[str]]:
    setup = client.post("/api/security/totp/setup", headers=csrf(client))
    assert setup.status_code == 200, setup.text
    body = setup.json()
    assert body["otpauth_uri"].startswith("otpauth://totp/")
    assert body["qr_svg"].startswith("data:image/svg+xml")
    secret = body["secret"]
    enabled = client.post("/api/security/totp/enable", json={"code": totp_code(secret)}, headers=csrf(client))
    assert enabled.status_code == 200, enabled.text
    return secret, enabled.json()["recovery_codes"]


def register_passkey(client: TestClient, authenticator: SoftAuthenticator, name: str = "iPhone"):
    opts = client.post("/api/passkeys/register/options", headers=csrf(client))
    assert opts.status_code == 200, opts.text
    body = opts.json()
    resp = client.post(
        "/api/passkeys/register/verify",
        json={"challenge_id": body["challenge_id"], "credential": authenticator.create(body["options"]), "name": name},
        headers=csrf(client),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def passkey_login(client: TestClient, authenticator: SoftAuthenticator):
    opts = client.post("/api/passkeys/login/options").json()
    return client.post(
        "/api/passkeys/login/verify",
        json={"challenge_id": opts["challenge_id"], "credential": authenticator.get(opts["options"])},
    )


def passkey_reauth(client: TestClient, authenticator: SoftAuthenticator):
    opts = client.post("/api/passkeys/reauth/options", headers=csrf(client))
    assert opts.status_code == 200, opts.text
    body = opts.json()
    return client.post(
        "/api/passkeys/reauth/verify",
        json={"challenge_id": body["challenge_id"], "credential": authenticator.get(body["options"])},
        headers=csrf(client),
    )


def make_session_stale(client: TestClient, SessionLocal, username: str = "alice") -> None:
    """ログインから時間が経ったセッション（再認証の期限切れ）を再現する。"""
    db = SessionLocal()
    try:
        user = db.query(db_models.User).filter(db_models.User.username == username).one()
        token = create_access_token(
            user_id=str(user.id),
            token_version=user.token_version,
            username=user.username,
            auth_at=int(time.time()) - 3600,
            amr="pwd",
        )
    finally:
        db.close()
    client.cookies.set("access_token", token, domain="testserver.local")


def login_with_password_device(new_client, username: str = "alice", password: str = PASSWORD) -> TestClient:
    """パスワードでしか使っていない別端末を再現する。"""
    other = new_client()
    resp = other.post("/api/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    assert other.get("/api/me").status_code == 200
    return other


# ---------------------------------------------------------------------------
# 再認証（重要操作の保護）
# ---------------------------------------------------------------------------


def test_sensitive_operations_require_recent_auth(env):
    client, SessionLocal, _ = env
    signup_and_login(client)
    make_session_stale(client, SessionLocal)

    # 通常の操作はそのまま使える
    assert client.get("/api/me").status_code == 200
    assert client.get("/api/passkeys").status_code == 200

    # 盗まれた Cookie で乗っ取りを固定化する操作はできない
    for method, path, kwargs in [
        ("post", "/api/passkeys/register/options", {}),
        ("post", "/api/security/password", {"json": {"new_password": NEW_PASSWORD}}),
        ("post", "/api/security/totp/setup", {}),
        ("delete", "/api/user", {}),
    ]:
        resp = getattr(client, method)(path, headers=csrf(client), **kwargs)
        assert resp.status_code == 403, (path, resp.text)
        assert resp.json()["detail"]["code"] == "reauth_required"

    status = client.get("/api/security").json()
    assert status["reauth_expires_at"] is None

    # パスワードで本人確認し直すと操作できる
    assert client.post("/api/security/reauth/password", json={"password": "wrong-pass1"}, headers=csrf(client)).status_code == 401
    reauth = client.post("/api/security/reauth/password", json={"password": PASSWORD}, headers=csrf(client))
    assert reauth.status_code == 200, reauth.text
    assert reauth.json()["reauth_expires_at"] is not None
    assert client.post("/api/passkeys/register/options", headers=csrf(client)).status_code == 200


def test_reauth_password_lockout(env):
    client, SessionLocal, _ = env
    signup_and_login(client)
    for _ in range(5):
        assert client.post("/api/security/reauth/password", json={"password": "wrong-pass1"}, headers=csrf(client)).status_code == 401
    locked = client.post("/api/security/reauth/password", json={"password": PASSWORD}, headers=csrf(client))
    assert locked.status_code == 429


def test_withdrawal_requires_recent_auth(env):
    client, SessionLocal, _ = env
    signup_and_login(client)
    make_session_stale(client, SessionLocal)
    assert client.delete("/api/user", headers=csrf(client)).status_code == 403
    assert client.post("/api/security/reauth/password", json={"password": PASSWORD}, headers=csrf(client)).status_code == 200
    assert client.delete("/api/user", headers=csrf(client)).status_code == 200


# ---------------------------------------------------------------------------
# パスワード変更
# ---------------------------------------------------------------------------


def test_password_change_logs_out_other_devices(env):
    client, _, new_client = env
    signup_and_login(client)
    other_device = login_with_password_device(new_client)

    resp = client.post("/api/security/password", json={"new_password": "weak"}, headers=csrf(client))
    assert resp.status_code == 422
    resp = client.post("/api/security/password", json={"new_password": NEW_PASSWORD}, headers=csrf(client))
    assert resp.status_code == 200, resp.text

    # この端末はログインしたまま、他の端末はログアウトされる
    assert client.get("/api/me").status_code == 200
    assert other_device.get("/api/me").status_code == 401

    fresh = new_client()
    assert fresh.post("/api/login", json={"username": "alice", "password": PASSWORD}).status_code == 401
    assert fresh.post("/api/login", json={"username": "alice", "password": NEW_PASSWORD}).status_code == 200


# ---------------------------------------------------------------------------
# 二要素認証（パスワードでしか使えない端末を守る構成）
# ---------------------------------------------------------------------------


def test_totp_protects_password_login_on_every_device(env):
    client, _, new_client = env
    signup_and_login(client)
    password_device = login_with_password_device(new_client)

    secret, codes = enable_totp(client)
    assert len(codes) == 10
    assert len(set(codes)) == 10
    status = client.get("/api/security").json()
    assert status["totp_enabled"] is True
    assert status["recovery_codes_remaining"] == 10

    # 二要素認証を有効にした端末以外（パスワードだけでログインしていた端末）は再ログインが必要
    assert client.get("/api/me").status_code == 200
    assert password_device.get("/api/me").status_code == 401

    # パスワードだけではログインできない（セッションは発行されない）
    device = new_client()
    first = device.post("/api/login", json={"username": "alice", "password": PASSWORD})
    assert first.status_code == 200
    body = first.json()
    assert body["mfa_required"] is True
    assert body["user"] is None
    assert device.cookies.get("access_token") is None
    # mfa_token はセッションとしては使えない
    assert device.get("/api/me", headers={"Authorization": f"Bearer {body['mfa_token']}"}).status_code == 401

    bad = device.post("/api/login/mfa", json={"mfa_token": body["mfa_token"], "code": "000000"})
    assert bad.status_code == 401
    code = totp_code(secret, 1)
    ok = device.post("/api/login/mfa", json={"mfa_token": body["mfa_token"], "code": code})
    assert ok.status_code == 200, ok.text
    assert ok.json()["user"]["username"] == "alice"
    assert device.get("/api/me").status_code == 200

    # 同じコードの再利用（盗み見たコードのリプレイ）は拒否
    replay_device = new_client()
    again = replay_device.post("/api/login", json={"username": "alice", "password": PASSWORD}).json()
    assert replay_device.post("/api/login/mfa", json={"mfa_token": again["mfa_token"], "code": code}).status_code == 401


def test_totp_recovery_code_is_single_use(env):
    client, _, new_client = env
    signup_and_login(client)
    _, codes = enable_totp(client)

    device = new_client()
    token = device.post("/api/login", json={"username": "alice", "password": PASSWORD}).json()["mfa_token"]
    # 入力ゆれ（小文字・ハイフンなし）を許容
    ok = device.post("/api/login/mfa", json={"mfa_token": token, "recovery_code": codes[0].lower().replace("-", "")})
    assert ok.status_code == 200, ok.text
    assert "残り 9 個" in ok.json()["message"]

    device2 = new_client()
    token2 = device2.post("/api/login", json={"username": "alice", "password": PASSWORD}).json()["mfa_token"]
    assert device2.post("/api/login/mfa", json={"mfa_token": token2, "recovery_code": codes[0]}).status_code == 401


def test_totp_step_lockout(env):
    client, _, new_client = env
    signup_and_login(client)
    secret, _ = enable_totp(client)

    device = new_client()
    token = device.post("/api/login", json={"username": "alice", "password": PASSWORD}).json()["mfa_token"]
    for _ in range(5):
        assert device.post("/api/login/mfa", json={"mfa_token": token, "code": "123456"}).status_code in (401,)
    locked = device.post("/api/login/mfa", json={"mfa_token": token, "code": totp_code(secret, 1)})
    assert locked.status_code == 429


def test_totp_enable_rejects_wrong_code_and_disable_cleans_up(env):
    client, _, new_client = env
    signup_and_login(client)
    setup = client.post("/api/security/totp/setup", headers=csrf(client)).json()
    assert client.post("/api/security/totp/enable", json={"code": "000000"}, headers=csrf(client)).status_code == 400
    assert client.get("/api/security").json()["totp_enabled"] is False

    enabled = client.post("/api/security/totp/enable", json={"code": totp_code(setup["secret"])}, headers=csrf(client))
    assert enabled.status_code == 200

    # 二要素認証が有効な場合、パスワードでの再認証にも確認コードが必要
    assert client.post("/api/security/reauth/password", json={"password": PASSWORD}, headers=csrf(client)).status_code == 401
    assert (
        client.post(
            "/api/security/reauth/password",
            json={"password": PASSWORD, "code": totp_code(setup["secret"], 1)},
            headers=csrf(client),
        ).status_code
        == 200
    )

    disabled = client.delete("/api/security/totp", headers=csrf(client))
    assert disabled.status_code == 200
    assert disabled.json()["totp_enabled"] is False
    assert disabled.json()["recovery_codes_remaining"] == 0

    device = new_client()
    resp = device.post("/api/login", json={"username": "alice", "password": PASSWORD})
    assert resp.json()["mfa_required"] is False


def test_regenerate_recovery_codes_invalidates_old_ones(env):
    client, _, new_client = env
    signup_and_login(client)
    _, old_codes = enable_totp(client)
    new_codes = client.post("/api/security/recovery-codes", headers=csrf(client)).json()["recovery_codes"]
    assert set(old_codes).isdisjoint(new_codes)

    device = new_client()
    token = device.post("/api/login", json={"username": "alice", "password": PASSWORD}).json()["mfa_token"]
    assert device.post("/api/login/mfa", json={"mfa_token": token, "recovery_code": old_codes[1]}).status_code == 401
    assert device.post("/api/login/mfa", json={"mfa_token": token, "recovery_code": new_codes[1]}).status_code == 200


# ---------------------------------------------------------------------------
# パスキーとの併用・パスキー専用化
# ---------------------------------------------------------------------------


def test_passkey_login_is_not_asked_for_totp(env):
    """パスキーは端末の所持 + 生体認証/PIN の二要素なので、確認コードは不要。"""
    client, _, new_client = env
    signup_and_login(client)
    auth = SoftAuthenticator()
    register_passkey(client, auth)
    enable_totp(client)

    device = new_client()
    resp = passkey_login(device, auth)
    assert resp.status_code == 200, resp.text
    assert device.get("/api/me").status_code == 200
    assert device.get("/api/security").json()["last_auth_method"] == "passkey"


def test_passkey_without_user_verification_is_rejected(env):
    client, _, new_client = env
    signup_and_login(client)
    no_pin_key = SoftAuthenticator(user_verified=False)
    opts = client.post("/api/passkeys/register/options", headers=csrf(client)).json()
    resp = client.post(
        "/api/passkeys/register/verify",
        json={"challenge_id": opts["challenge_id"], "credential": no_pin_key.create(opts["options"])},
        headers=csrf(client),
    )
    assert resp.status_code == 400


def test_disable_password_login_requires_passkey_reauth(env):
    client, _, new_client = env
    signup_and_login(client)
    auth = SoftAuthenticator()
    register_passkey(client, auth)

    # パスワードでの本人確認だけでは無効化できない（パスキーが使えることを確認する）
    resp = client.post("/api/security/password-login/disable", headers=csrf(client))
    assert resp.status_code == 403
    assert resp.json()["detail"]["code"] == "passkey_reauth_required"

    # 他人のパスキーでは再認証できない
    bob_auth = SoftAuthenticator()
    bob = new_client()
    signup_and_login(bob, "bob")
    register_passkey(bob, bob_auth)
    opts = client.post("/api/passkeys/reauth/options", headers=csrf(client)).json()
    assert [c["id"] for c in opts["options"]["allowCredentials"]] == [auth.credential_id_b64]
    wrong = client.post(
        "/api/passkeys/reauth/verify",
        json={"challenge_id": opts["challenge_id"], "credential": bob_auth.get(opts["options"])},
        headers=csrf(client),
    )
    assert wrong.status_code == 401

    assert passkey_reauth(client, auth).status_code == 200
    assert client.post("/api/security/password-login/disable", headers=csrf(client)).status_code == 200


def test_passkey_only_account_full_flow(env):
    client, _, new_client = env
    signup_and_login(client)
    password_device = login_with_password_device(new_client)
    auth = SoftAuthenticator()
    register_passkey(client, auth)
    assert passkey_reauth(client, auth).status_code == 200

    resp = client.post("/api/security/password-login/disable", headers=csrf(client))
    assert resp.status_code == 200, resp.text
    codes = resp.json()["recovery_codes"]
    assert len(codes) == 10
    assert resp.json()["status"]["password_login_enabled"] is False

    # パスワードでログインしていた他の端末はログアウトされ、この端末は継続
    assert password_device.get("/api/me").status_code == 401
    assert client.get("/api/me").status_code == 200

    # 正しいパスワードでも間違ったパスワードでも同じ応答（正誤を漏らさない）
    device = new_client()
    for pw in (PASSWORD, "WrongPass999"):
        blocked = device.post("/api/login", json={"username": "alice", "password": pw})
        assert blocked.status_code == 403
        assert blocked.json()["detail"]["code"] == "password_login_disabled"

    # パスワードでの再認証もできない
    assert client.post("/api/security/reauth/password", json={"password": PASSWORD}, headers=csrf(client)).status_code == 400

    # パスキーではログインできる
    assert passkey_login(device, auth).status_code == 200

    # 最後のパスキーは削除できない（締め出し防止）
    passkey_id = client.get("/api/passkeys").json()[0]["id"]
    assert client.delete(f"/api/passkeys/{passkey_id}", headers=csrf(client)).status_code == 400

    # 端末をすべて失った場合はリカバリーコードで復旧
    lost = new_client()
    assert lost.post("/api/login/recovery", json={"username": "alice", "recovery_code": "AAAAA-BBBBB"}).status_code == 401
    rec = lost.post("/api/login/recovery", json={"username": "alice", "recovery_code": codes[0]})
    assert rec.status_code == 200, rec.text
    assert rec.json()["recovery_codes_remaining"] == 9
    assert lost.get("/api/me").status_code == 200
    # 復旧直後は新しいパスキーを登録できる
    register_passkey(lost, SoftAuthenticator(), name="新しいiPhone")
    assert lost.post("/api/login/recovery", json={"username": "alice", "recovery_code": codes[0]}).status_code == 401


def test_reenable_password_login(env):
    client, _, new_client = env
    signup_and_login(client)
    auth = SoftAuthenticator()
    register_passkey(client, auth)
    assert passkey_reauth(client, auth).status_code == 200
    assert client.post("/api/security/password-login/disable", headers=csrf(client)).status_code == 200

    # 再有効化には新しいパスワードを設定する（以前のパスワードは復活しない）
    resp = client.post("/api/security/password", json={"new_password": NEW_PASSWORD}, headers=csrf(client))
    assert resp.status_code == 200
    assert resp.json()["password_login_enabled"] is True
    assert resp.json()["recovery_codes_remaining"] == 0

    device = new_client()
    assert device.post("/api/login", json={"username": "alice", "password": PASSWORD}).status_code == 401
    assert device.post("/api/login", json={"username": "alice", "password": NEW_PASSWORD}).status_code == 200


def test_recovery_login_only_for_passkey_only_accounts(env):
    client, _, new_client = env
    signup_and_login(client)
    _, codes = enable_totp(client)
    # パスワードが有効なアカウントでは、リカバリーコード単独でのログインはできない（パスワード + コードが必要）
    device = new_client()
    assert device.post("/api/login/recovery", json={"username": "alice", "recovery_code": codes[0]}).status_code == 401


def test_security_status(env):
    client, _, _ = env
    signup_and_login(client)
    status = client.get("/api/security").json()
    assert status == {
        **status,
        "password_login_enabled": True,
        "totp_enabled": False,
        "passkey_count": 0,
        "synced_passkey_count": 0,
        "recovery_codes_remaining": 0,
        "last_auth_method": "pwd",
    }
    assert status["reauth_expires_at"] is not None
    register_passkey(client, SoftAuthenticator(synced=True))
    register_passkey(client, SoftAuthenticator(synced=False), name="Security key")
    status = client.get("/api/security").json()
    assert status["passkey_count"] == 2
    assert status["synced_passkey_count"] == 1
