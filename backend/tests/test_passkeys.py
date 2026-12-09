"""パスキー（WebAuthn）API のテスト。

ソフトウェア認証器（tests/soft_authenticator.py）で本物の署名付きレスポンスを生成し、
py_webauthn による検証はモックせずに通している。
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import db_models
from database import Base, get_db
from main import app
from rate_limiter import login_guard, rate_limiter
from routers import passkeys as passkeys_router
from soft_authenticator import SoftAuthenticator

PASSWORD = "Password123"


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

    with TestClient(app) as client:
        yield client, TestingSessionLocal

    app.dependency_overrides.clear()
    rate_limiter.reset()
    login_guard.reset()
    Base.metadata.drop_all(bind=engine)


def _signup_and_login(client: TestClient, username: str = "alice") -> str:
    client.cookies.clear()
    assert client.post("/api/signup", json={"username": username, "password": PASSWORD}).status_code == 201
    assert client.post("/api/login", json={"username": username, "password": PASSWORD}).status_code == 200
    return client.cookies.get("csrf_token")


def _register(client: TestClient, csrf: str, authenticator: SoftAuthenticator, name: str = "テスト端末", **kwargs):
    opts_resp = client.post("/api/passkeys/register/options", headers={"X-CSRF-Token": csrf})
    assert opts_resp.status_code == 200, opts_resp.text
    body = opts_resp.json()
    credential = authenticator.create(body["options"], **kwargs)
    return client.post(
        "/api/passkeys/register/verify",
        json={"challenge_id": body["challenge_id"], "credential": credential, "name": name},
        headers={"X-CSRF-Token": csrf},
    ), body


def _passkey_login(client: TestClient, authenticator: SoftAuthenticator, **kwargs):
    opts_resp = client.post("/api/passkeys/login/options")
    assert opts_resp.status_code == 200, opts_resp.text
    body = opts_resp.json()
    assertion = authenticator.get(body["options"], **kwargs)
    return client.post(
        "/api/passkeys/login/verify",
        json={"challenge_id": body["challenge_id"], "credential": assertion},
    ), body


def test_register_then_login_with_passkey(env):
    client, _ = env
    csrf = _signup_and_login(client)
    auth = SoftAuthenticator()

    reg_resp, reg_body = _register(client, csrf, auth, name="iPhone")
    assert reg_resp.status_code == 201, reg_resp.text
    created = reg_resp.json()
    assert created["name"] == "iPhone"
    assert created["backed_up"] is True
    assert created["transports"] == ["internal", "hybrid"]
    assert created["last_used_at"] is None

    # 登録オプション: discoverable credential 必須・UV preferred・RP ID は設定値
    opts = reg_body["options"]
    assert opts["rp"]["id"] == "localhost"
    assert opts["authenticatorSelection"]["residentKey"] == "required"
    assert opts["authenticatorSelection"]["userVerification"] == "preferred"
    assert opts["user"]["name"] == "alice"

    # ログアウトして Cookie を破棄 → パスキーでログイン
    assert client.post("/api/logout", headers={"X-CSRF-Token": csrf}).status_code == 200
    client.cookies.clear()
    assert client.get("/api/me").status_code == 401

    login_resp, login_body = _passkey_login(client, auth)
    assert login_resp.status_code == 200, login_resp.text
    assert login_resp.json()["user"]["username"] == "alice"
    assert "access_token" not in login_resp.json()
    # ユーザー名入力不要の discoverable ログイン（allowCredentials 空）
    assert login_body["options"].get("allowCredentials", []) == []
    assert login_body["options"]["userVerification"] == "preferred"

    # パスワードログインと同じセッション Cookie が発行される
    assert client.cookies.get("access_token")
    assert client.cookies.get("csrf_token")
    assert client.get("/api/me").json()["username"] == "alice"

    listed = client.get("/api/passkeys").json()
    assert len(listed) == 1
    assert listed[0]["last_used_at"] is not None

    # パスワードログインも引き続き利用できる
    client.cookies.clear()
    assert client.post("/api/login", json={"username": "alice", "password": PASSWORD}).status_code == 200


def test_multiple_passkeys_list_rename_delete(env):
    client, _ = env
    csrf = _signup_and_login(client)
    phone = SoftAuthenticator()
    laptop = SoftAuthenticator(synced=False, transports=["internal"])

    assert _register(client, csrf, phone, name="iPhone")[0].status_code == 201

    # 2台目: 登録済みのパスキーは excludeCredentials に含まれる（同じ認証器での二重登録防止）
    resp2, body2 = _register(client, csrf, laptop, name="Windows PC")
    assert resp2.status_code == 201
    excluded = [c["id"] for c in body2["options"]["excludeCredentials"]]
    assert excluded == [phone.credential_id_b64]

    listed = client.get("/api/passkeys").json()
    assert [p["name"] for p in listed] == ["iPhone", "Windows PC"]
    assert listed[1]["backed_up"] is False

    # 名前変更
    laptop_id = listed[1]["id"]
    rename = client.patch(f"/api/passkeys/{laptop_id}", json={"name": "  仕事用PC  "}, headers={"X-CSRF-Token": csrf})
    assert rename.status_code == 200
    assert rename.json()["name"] == "仕事用PC"
    assert client.patch(f"/api/passkeys/{laptop_id}", json={"name": "   "}, headers={"X-CSRF-Token": csrf}).status_code == 422

    # どちらの端末でもログインできる（デバイス固定の認証器はカウンタが増える）
    client.cookies.clear()
    assert _passkey_login(client, laptop)[0].status_code == 200
    assert _passkey_login(client, laptop)[0].status_code == 200
    client.cookies.clear()
    assert _passkey_login(client, phone)[0].status_code == 200
    csrf = client.cookies.get("csrf_token")

    # 削除したパスキーではログインできない
    phone_id = listed[0]["id"]
    assert client.delete(f"/api/passkeys/{phone_id}", headers={"X-CSRF-Token": csrf}).status_code == 200
    assert [p["name"] for p in client.get("/api/passkeys").json()] == ["仕事用PC"]
    client.cookies.clear()
    assert _passkey_login(client, phone)[0].status_code == 401
    assert _passkey_login(client, laptop)[0].status_code == 200


def test_same_authenticator_cannot_be_registered_twice(env):
    client, _ = env
    csrf = _signup_and_login(client)
    auth = SoftAuthenticator()
    assert _register(client, csrf, auth)[0].status_code == 201
    dup, _ = _register(client, csrf, auth)
    assert dup.status_code == 400


def test_registration_requires_auth_and_csrf(env):
    client, _ = env
    assert client.post("/api/passkeys/register/options").status_code in (401, 403)
    assert client.get("/api/passkeys").status_code == 401

    _signup_and_login(client)
    # CSRF ヘッダなし
    assert client.post("/api/passkeys/register/options").status_code == 403


def test_challenge_is_single_use_and_bound_to_purpose(env):
    client, _ = env
    csrf = _signup_and_login(client)
    auth = SoftAuthenticator()
    reg_resp, reg_body = _register(client, csrf, auth)
    assert reg_resp.status_code == 201

    # 同じ登録チャレンジの再利用は拒否
    replay = client.post(
        "/api/passkeys/register/verify",
        json={"challenge_id": reg_body["challenge_id"], "credential": SoftAuthenticator().create(reg_body["options"])},
        headers={"X-CSRF-Token": csrf},
    )
    assert replay.status_code == 400

    client.cookies.clear()
    login_resp, login_body = _passkey_login(client, auth)
    assert login_resp.status_code == 200
    # 同じログインチャレンジでのリプレイは拒否
    replay_login = client.post(
        "/api/passkeys/login/verify",
        json={"challenge_id": login_body["challenge_id"], "credential": auth.get(login_body["options"])},
    )
    assert replay_login.status_code == 400

    # 登録用チャレンジをログインに流用することはできない
    csrf = client.cookies.get("csrf_token")
    reg_opts = client.post("/api/passkeys/register/options", headers={"X-CSRF-Token": csrf}).json()
    client.cookies.clear()
    cross = client.post(
        "/api/passkeys/login/verify",
        json={"challenge_id": reg_opts["challenge_id"], "credential": auth.get({"challenge": reg_opts["options"]["challenge"]})},
    )
    assert cross.status_code == 400


def test_expired_challenge_is_rejected(env):
    client, SessionLocal = env
    csrf = _signup_and_login(client)
    auth = SoftAuthenticator()
    assert _register(client, csrf, auth)[0].status_code == 201
    client.cookies.clear()

    body = client.post("/api/passkeys/login/options").json()
    db = SessionLocal()
    try:
        row = db.query(db_models.WebAuthnChallenge).one()
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()

    resp = client.post(
        "/api/passkeys/login/verify",
        json={"challenge_id": body["challenge_id"], "credential": auth.get(body["options"])},
    )
    assert resp.status_code == 400
    assert client.cookies.get("access_token") is None


def test_wrong_origin_and_rp_are_rejected(env):
    client, _ = env
    csrf = _signup_and_login(client)

    # フィッシングサイト（別 Origin）での登録は拒否
    evil = SoftAuthenticator()
    resp, _ = _register(client, csrf, evil, origin="https://evil.example.com")
    assert resp.status_code == 400

    auth = SoftAuthenticator()
    assert _register(client, csrf, auth)[0].status_code == 201
    client.cookies.clear()

    bad_origin, _ = _passkey_login(client, auth, origin="https://evil.example.com")
    assert bad_origin.status_code == 401

    # 別 RP ID で署名されたアサーションは拒否
    opts = client.post("/api/passkeys/login/options").json()
    assertion = auth.get({**opts["options"], "rpId": "evil.example.com"})
    bad_rp = client.post("/api/passkeys/login/verify", json={"challenge_id": opts["challenge_id"], "credential": assertion})
    assert bad_rp.status_code == 401
    assert client.cookies.get("access_token") is None


def test_unknown_credential_and_tampered_signature(env):
    client, _ = env
    csrf = _signup_and_login(client)
    auth = SoftAuthenticator()
    assert _register(client, csrf, auth)[0].status_code == 201
    client.cookies.clear()

    # 未登録の認証器
    assert _passkey_login(client, SoftAuthenticator())[0].status_code == 401

    # 別の秘密鍵で署名（credential ID を詐称）
    impostor = SoftAuthenticator()
    impostor.credential_id = auth.credential_id
    impostor.user_handle = auth.user_handle
    assert _passkey_login(client, impostor)[0].status_code == 401

    # userHandle が別ユーザーを指す
    assert _passkey_login(client, auth, user_handle=b"\x00" * 16)[0].status_code == 401


def test_sign_count_regression_is_rejected(env):
    client, _ = env
    csrf = _signup_and_login(client)
    device_bound = SoftAuthenticator(synced=False)
    assert _register(client, csrf, device_bound)[0].status_code == 201
    client.cookies.clear()

    assert _passkey_login(client, device_bound, sign_count=5)[0].status_code == 200
    # クローンされた認証器の疑い（カウンタ巻き戻り）
    assert _passkey_login(client, device_bound, sign_count=3)[0].status_code == 401


def test_other_user_cannot_manage_passkeys(env):
    client, _ = env
    csrf = _signup_and_login(client, "alice")
    assert _register(client, csrf, SoftAuthenticator())[0].status_code == 201
    alice_passkey_id = client.get("/api/passkeys").json()[0]["id"]

    bob_csrf = _signup_and_login(client, "bob")
    assert client.get("/api/passkeys").json() == []
    assert client.delete(f"/api/passkeys/{alice_passkey_id}", headers={"X-CSRF-Token": bob_csrf}).status_code == 404
    assert (
        client.patch(f"/api/passkeys/{alice_passkey_id}", json={"name": "x"}, headers={"X-CSRF-Token": bob_csrf}).status_code
        == 404
    )


def test_bob_cannot_use_alices_registration_challenge(env):
    client, _ = env
    alice_csrf = _signup_and_login(client, "alice")
    alice_opts = client.post("/api/passkeys/register/options", headers={"X-CSRF-Token": alice_csrf}).json()

    bob_csrf = _signup_and_login(client, "bob")
    resp = client.post(
        "/api/passkeys/register/verify",
        json={"challenge_id": alice_opts["challenge_id"], "credential": SoftAuthenticator().create(alice_opts["options"])},
        headers={"X-CSRF-Token": bob_csrf},
    )
    assert resp.status_code == 400
    assert client.get("/api/passkeys").json() == []


def test_withdrawal_deletes_passkeys(env):
    client, SessionLocal = env
    csrf = _signup_and_login(client)
    auth = SoftAuthenticator()
    assert _register(client, csrf, auth)[0].status_code == 201

    assert client.delete("/api/user", headers={"X-CSRF-Token": csrf}).status_code == 200
    db = SessionLocal()
    try:
        assert db.query(db_models.WebAuthnCredential).count() == 0
    finally:
        db.close()

    client.cookies.clear()
    assert _passkey_login(client, auth)[0].status_code == 401


def test_passkey_endpoints_disabled_without_config(env, monkeypatch):
    client, _ = env
    monkeypatch.setattr(passkeys_router, "WEBAUTHN_ENABLED", False)
    assert client.post("/api/passkeys/login/options").status_code == 503


def test_passkey_login_rate_limited(env):
    client, _ = env
    statuses = [client.post("/api/passkeys/login/options").status_code for _ in range(12)]
    assert statuses[:10] == [200] * 10
    assert statuses[-1] == 429
