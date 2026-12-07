import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, get_db
from main import app
from rate_limiter import login_guard, rate_limiter
from security_logging import sanitize_log_text


@pytest.fixture()
def isolated_client():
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
        yield client

    app.dependency_overrides.clear()
    rate_limiter.reset()
    login_guard.reset()
    Base.metadata.drop_all(bind=engine)


def test_security_headers_present(isolated_client: TestClient):
    resp = isolated_client.get("/api/health")
    assert resp.status_code == 200
    assert resp.headers.get("X-Frame-Options") == "DENY"
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert resp.headers.get("Permissions-Policy") == "camera=(), microphone=(), geolocation=()"
    assert "frame-ancestors 'none'" in resp.headers.get("Content-Security-Policy", "")


def test_signup_validation_enforces_strong_credentials(isolated_client: TestClient):
    # パスワードが短すぎる・数字なし
    resp_weak = isolated_client.post("/api/signup", json={"username": "validuser", "password": "abc"})
    assert resp_weak.status_code == 422

    resp_no_digit = isolated_client.post("/api/signup", json={"username": "validuser", "password": "onlyletters"})
    assert resp_no_digit.status_code == 422

    # ユーザー名不正文字
    resp_bad_user = isolated_client.post("/api/signup", json={"username": "bad user!", "password": "Password123"})
    assert resp_bad_user.status_code == 422

    # 正常登録
    resp_ok = isolated_client.post("/api/signup", json={"username": "alice_01", "password": "Password123"})
    assert resp_ok.status_code == 201


def test_cookie_auth_csrf_logout_and_withdrawal_token_invalidation(isolated_client: TestClient):
    # 1. ユーザー登録 & ログイン
    assert isolated_client.post("/api/signup", json={"username": "alice", "password": "Password123"}).status_code == 201
    login_resp = isolated_client.post("/api/login", json={"username": "alice", "password": "Password123"})
    assert login_resp.status_code == 200
    body = login_resp.json()
    assert "access_token" not in body
    assert body["user"]["username"] == "alice"

    # Cookie がセットされていること
    assert "access_token" in isolated_client.cookies
    csrf_token = isolated_client.cookies.get("csrf_token")
    assert csrf_token

    # 認証ユーザー取得
    me_resp = isolated_client.get("/api/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["username"] == "alice"

    # 2. CSRF ヘッダなしの履歴作成は 403 でブロック
    history_payload = {
        "symbol": "7203.T",
        "symbol_name": "Toyota",
        "trade_style": "long_hold",
        "signal": "Buy",
        "total_score": 72.0,
        "max_score": 100.0,
        "analysis_mode": "基本モード",
        "result_json": json.dumps({"symbol": "7203.T", "signal": "Buy"}),
    }
    no_csrf_resp = isolated_client.post("/api/history", json=history_payload)
    assert no_csrf_resp.status_code == 403

    # CSRF ヘッダ付きなら成功
    ok_hist_resp = isolated_client.post(
        "/api/history",
        json=history_payload,
        headers={"X-CSRF-Token": csrf_token},
    )
    assert ok_hist_resp.status_code == 200
    hist_id = ok_hist_resp.json()["id"]

    # 3. 別ユーザーによる IDOR 削除防止
    old_cookies = dict(isolated_client.cookies)
    isolated_client.cookies.clear()
    assert isolated_client.post("/api/signup", json={"username": "bob", "password": "Password123"}).status_code == 201
    bob_login = isolated_client.post("/api/login", json={"username": "bob", "password": "Password123"})
    assert bob_login.status_code == 200
    bob_csrf = isolated_client.cookies.get("csrf_token")
    idor_resp = isolated_client.delete(
        f"/api/history/{hist_id}",
        headers={"X-CSRF-Token": bob_csrf},
    )
    assert idor_resp.status_code == 404

    # 4. alice のセッションに戻してログアウト → 旧 Cookie は server-side token_version で拒否される
    isolated_client.cookies.clear()
    for k, v in old_cookies.items():
        isolated_client.cookies.set(k, v)

    logout_resp = isolated_client.post("/api/logout", headers={"X-CSRF-Token": csrf_token})
    assert logout_resp.status_code == 200

    # 意図的に古い access_token を再送しても 401
    isolated_client.cookies.clear()
    isolated_client.cookies.set("access_token", old_cookies["access_token"], domain="testserver.local")
    assert isolated_client.get("/api/me").status_code == 401

    # 5. 再ログインして退会 → 退会後同名ユーザー再作成しても旧トークンは拒否される
    isolated_client.cookies.clear()
    relogin = isolated_client.post("/api/login", json={"username": "alice", "password": "Password123"})
    assert relogin.status_code == 200
    alice_token_before_withdraw = relogin.cookies.get("access_token")
    alice_csrf = relogin.cookies.get("csrf_token")

    withdraw_resp = isolated_client.delete("/api/user", headers={"X-CSRF-Token": alice_csrf})
    assert withdraw_resp.status_code == 200

    # 同名で新規ユーザー作成
    assert isolated_client.post("/api/signup", json={"username": "alice", "password": "Password456"}).status_code == 201

    # 退会前トークンを使用（UUID不一致により拒否されるべき）
    isolated_client.cookies.clear()
    isolated_client.cookies.set("access_token", alice_token_before_withdraw, domain="testserver.local")
    assert isolated_client.get("/api/me").status_code == 401


def test_login_bruteforce_lockout(isolated_client: TestClient):
    isolated_client.post("/api/signup", json={"username": "targetuser", "password": "Password123"})
    for _ in range(5):
        resp = isolated_client.post("/api/login", json={"username": "targetuser", "password": "WrongPassword1"})
        assert resp.status_code == 401

    locked_resp = isolated_client.post("/api/login", json={"username": "targetuser", "password": "Password123"})
    assert locked_resp.status_code == 429
    assert "Retry-After" in locked_resp.headers


def test_analyze_input_validation_blocks_injection(isolated_client: TestClient):
    resp = isolated_client.post(
        "/api/analyze",
        json={"symbol": "http://evil.com", "trade_style": "swing", "timeframe": "1d"},
    )
    assert resp.status_code == 422


def test_sensitive_log_sanitization():
    raw = "Error calling Gemini key=AIzaSyDummySecretKey123456789012345 with Bearer abc.def.ghi and refreshtoken=mysecret"
    masked = sanitize_log_text(raw)
    assert "AIzaSyDummySecretKey" not in masked
    assert "abc.def.ghi" not in masked
    assert "mysecret" not in masked
    assert "[REDACTED_GEMINI_KEY]" in masked
    assert "[REDACTED_TOKEN]" in masked
