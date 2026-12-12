import os
import secrets
from typing import List, Optional


def _parse_bool(value: Optional[str], default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


ENVIRONMENT = (
    os.environ.get("ENVIRONMENT")
    or os.environ.get("APP_ENV")
    or ("production" if (os.environ.get("RENDER") or os.environ.get("VERCEL") or os.environ.get("PRODUCTION")) else "development")
).strip().lower()

IS_PRODUCTION = ENVIRONMENT in {"prod", "production"}
IS_TEST = ENVIRONMENT == "test" or bool(os.environ.get("PYTEST_CURRENT_TEST"))

# JWT設定
_raw_jwt_secret = os.environ.get("JWT_SECRET", "").strip()
_INSECURE_SECRETS = {
    "",
    "dev-secret-key-change-this-in-production",
    "secret",
    "changeme",
}

if IS_PRODUCTION:
    if _raw_jwt_secret in _INSECURE_SECRETS or len(_raw_jwt_secret) < 32:
        raise RuntimeError(
            "CRITICAL SECURITY ERROR: JWT_SECRET must be set to a strong random value (32+ chars) in production."
        )
    JWT_SECRET = _raw_jwt_secret
else:
    if _raw_jwt_secret and _raw_jwt_secret not in _INSECURE_SECRETS:
        JWT_SECRET = _raw_jwt_secret
    else:
        # 開発・テスト用の一時シークレット（ハードコード定数を使わない）
        JWT_SECRET = secrets.token_urlsafe(48)

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24)))

# Cookie設定
ACCESS_COOKIE_NAME = "access_token"
CSRF_COOKIE_NAME = "csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"

COOKIE_SECURE = _parse_bool(os.environ.get("COOKIE_SECURE"), default=IS_PRODUCTION)
_samesite = os.environ.get("COOKIE_SAMESITE", "lax").strip().lower()
COOKIE_SAMESITE = _samesite if _samesite in {"lax", "strict", "none"} else "lax"
if COOKIE_SAMESITE == "none" and not COOKIE_SECURE:
    # SameSite=None はブラウザ仕様上 Secure 必須のため本番環境相当でのみ許可
    COOKIE_SAMESITE = "lax"

# CORS設定（本番環境でワイルドカード '*' を禁止）
_cors_raw = os.environ.get("CORS_ORIGINS", "").strip()
if _cors_raw:
    ALLOWED_ORIGINS: List[str] = [
        origin.strip().rstrip("/")
        for origin in _cors_raw.split(",")
        if origin.strip()
    ]
    if "*" in ALLOWED_ORIGINS:
        raise RuntimeError(
            "CRITICAL SECURITY ERROR: Wildcard '*' is not allowed in CORS_ORIGINS when credentialed auth is enabled."
        )
else:
    if IS_PRODUCTION:
        ALLOWED_ORIGINS = []
    else:
        ALLOWED_ORIGINS = [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]

# Cookie認証と併用するプレビューURLの正規表現許可は避け、完全一致の Origin のみ許可する。
_cors_origin_regex = os.environ.get("CORS_ORIGIN_REGEX", "").strip()
if _cors_origin_regex:
    raise RuntimeError(
        "CORS_ORIGIN_REGEX is not supported with credentialed auth. Add each exact frontend URL to CORS_ORIGINS."
    )
CORS_ORIGIN_REGEX: Optional[str] = None

# リバースプロキシ設定
TRUSTED_PROXY_COUNT = max(0, int(os.environ.get("TRUSTED_PROXY_COUNT", "1" if IS_PRODUCTION else "0")))

# キャッシュ設定
MACRO_CACHE_TTL_SECONDS = int(os.environ.get("MACRO_CACHE_TTL_SECONDS", "300"))

# WebAuthn（パスキー）設定
# RP ID はブラウザで開いているフロントエンドのドメイン（例: your-app.vercel.app）。
# Render の API ドメインではない点に注意（/api は Vercel rewrites で同一オリジン化しているため）。
# IP アドレスは RP ID に使えないため、ローカル開発は http://localhost:5173 で開くこと。
WEBAUTHN_RP_ID = os.environ.get("WEBAUTHN_RP_ID", "").strip().lower() or (None if IS_PRODUCTION else "localhost")
WEBAUTHN_RP_NAME = os.environ.get("WEBAUTHN_RP_NAME", "").strip() or "TradeAlgo Pro"
_webauthn_origins_raw = os.environ.get("WEBAUTHN_ORIGINS", "").strip()
if _webauthn_origins_raw:
    WEBAUTHN_ORIGINS: List[str] = [
        origin.strip().rstrip("/")
        for origin in _webauthn_origins_raw.split(",")
        if origin.strip()
    ]
elif IS_PRODUCTION:
    WEBAUTHN_ORIGINS = []
else:
    WEBAUTHN_ORIGINS = ["http://localhost:5173"]
if "*" in WEBAUTHN_ORIGINS:
    raise RuntimeError("Wildcard '*' is not allowed in WEBAUTHN_ORIGINS. List each exact frontend origin.")
# RP ID / 期待 Origin が未設定の本番環境ではパスキー機能を無効化する（パスワードログインは影響なし）
WEBAUTHN_ENABLED = bool(WEBAUTHN_RP_ID and WEBAUTHN_ORIGINS)
WEBAUTHN_CHALLENGE_TTL_SECONDS = int(os.environ.get("WEBAUTHN_CHALLENGE_TTL_SECONDS", "300"))
WEBAUTHN_MAX_CREDENTIALS_PER_USER = 20


def _origin_matches_rp_id(origin: str, rp_id: str) -> bool:
    from urllib.parse import urlsplit

    host = (urlsplit(origin).hostname or "").lower()
    return host == rp_id or host.endswith("." + rp_id)


if WEBAUTHN_ENABLED:
    _mismatched = [o for o in WEBAUTHN_ORIGINS if not _origin_matches_rp_id(o, WEBAUTHN_RP_ID)]
    if _mismatched:
        raise RuntimeError(
            f"WEBAUTHN_ORIGINS must be on WEBAUTHN_RP_ID ({WEBAUTHN_RP_ID}) or its subdomains: {', '.join(_mismatched)}"
        )


# アカウント保護（再認証・二要素認証）設定
# パスキーの追加・削除、パスワード変更、二要素認証の設定、退会などの重要操作は
# 直近この秒数以内に本人確認（ログインまたは再認証）していることを必須にする。
REAUTH_MAX_AGE_SECONDS = int(os.environ.get("REAUTH_MAX_AGE_SECONDS", "600"))
# パスワード入力後、二要素認証コードの入力を待つ一時トークンの有効期限
MFA_LOGIN_TOKEN_TTL_SECONDS = 300
# 認証アプリ（TOTP）の設定を開始してから有効化するまでの猶予
TOTP_SETUP_TTL_SECONDS = 900
# TOTP シークレットの暗号化キー（未設定時は JWT_SECRET から派生）。
# JWT_SECRET をローテーションしても二要素認証が壊れないよう、本番では個別に設定することを推奨。
MFA_ENCRYPTION_KEY_MATERIAL = (os.environ.get("MFA_ENCRYPTION_KEY", "").strip() or JWT_SECRET).encode("utf-8")
MFA_ISSUER_NAME = WEBAUTHN_RP_NAME
RECOVERY_CODE_COUNT = 10
