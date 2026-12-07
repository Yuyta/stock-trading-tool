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
