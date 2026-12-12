from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

import db_models
from config import ALLOWED_ORIGINS, CORS_ORIGIN_REGEX, IS_PRODUCTION
from database import SessionLocal, engine, ensure_schema_compatibility
from rate_limiter import get_client_ip, rate_limiter
from routers import analysis, auth, history, insights, passkeys, portfolio, preferences, security, watchlist
from security_logging import configure_logging

logger = configure_logging()

# DB初期化・既存テーブル互換マイグレーション
db_models.Base.metadata.create_all(bind=engine)
ensure_schema_compatibility(engine)


def _backfill_history_metrics() -> None:
    """既存履歴の metrics_json を補完する。失敗しても API の起動は止めない。"""
    from services.history_metrics import backfill_history_metrics

    db = SessionLocal()
    try:
        backfill_history_metrics(db)
    except Exception:
        db.rollback()
        logger.exception("Failed to backfill history metrics")
    finally:
        db.close()


_backfill_history_metrics()

app = FastAPI(
    title="Stock Analyzer API",
    version="2.0.0",
    docs_url=None if IS_PRODUCTION else "/docs",
    redoc_url=None if IS_PRODUCTION else "/redoc",
    openapi_url=None if IS_PRODUCTION else "/openapi.json",
)


# ミドルウェアは後に登録したものほど外側で実行される:
#   CORS → セキュリティヘッダ → グローバルレート制限 → 例外ハンドリング → ルーター
# 例外ハンドリングを内側に置くことで、500/429 応答にも CORS・セキュリティヘッダが付与される。
@app.middleware("http")
async def catch_unhandled_exceptions(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception:
        logger.exception("Unhandled server error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "サーバー内部でエラーが発生しました"},
        )


@app.middleware("http")
async def global_rate_limit_middleware(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)

    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(f"global:{client_ip}", limit=100, window_seconds=60)
    if not allowed:
        logger.warning("Global rate limit exceeded for IP: %s", client_ip)
        return JSONResponse(
            status_code=429,
            content={"detail": "リクエストが多すぎます。しばらく待ってから再度お試しください。"},
            headers={"Retry-After": str(retry_after)},
        )

    return await call_next(request)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none';"
    if IS_PRODUCTION:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


cors_kwargs = {
    "allow_origins": ALLOWED_ORIGINS,
    "allow_credentials": True,
    "allow_methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    "allow_headers": ["Content-Type", "Authorization", "X-CSRF-Token"],
}
if CORS_ORIGIN_REGEX:
    cors_kwargs["allow_origin_regex"] = CORS_ORIGIN_REGEX

app.add_middleware(CORSMiddleware, **cors_kwargs)

app.include_router(auth.router)
app.include_router(passkeys.router)
app.include_router(security.router)
app.include_router(history.router)
app.include_router(insights.router)
app.include_router(watchlist.router)
app.include_router(portfolio.router)
app.include_router(preferences.router)
app.include_router(analysis.router)
