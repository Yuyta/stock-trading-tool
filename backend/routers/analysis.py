import logging
import re
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import db_models
from analyzer import analyze
from database import get_db
from models import AnalysisResult, AnalyzeRequest, SearchResponse
from rate_limiter import get_client_ip, rate_limiter

logger = logging.getLogger("stock-analyzer")
router = APIRouter(prefix="/api", tags=["analysis"])


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/health/db")
def health_db(request: Request, db: Session = Depends(get_db)):
    """DB まで届くヘルスチェック。Supabase 無料枠の一時停止を防ぐ定期実行（GitHub Actions）から呼ばれる。"""
    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(f"health-db:{client_ip}", limit=10, window_seconds=60)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="リクエストが多すぎます。",
            headers={"Retry-After": str(retry_after)},
        )
    try:
        db.execute(select(db_models.User.id).limit(1)).first()
    except SQLAlchemyError as exc:
        logger.error("Database health check failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="データベースに接続できません",
        ) from exc
    return {"status": "ok"}


@router.post("/analyze", response_model=AnalysisResult)
def analyze_endpoint(request_data: AnalyzeRequest, request: Request):
    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(f"analyze:{client_ip}", limit=20, window_seconds=60)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="分析リクエストが多すぎます。少し待ってから再度実行してください。",
            headers={"Retry-After": str(retry_after)},
        )
    return analyze(request_data)


@router.get("/search", response_model=SearchResponse)
def search_ticker(request: Request, q: str = Query(default="", max_length=50)):
    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(f"search:{client_ip}", limit=60, window_seconds=60)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="検索リクエストが多すぎます。",
            headers={"Retry-After": str(retry_after)},
        )

    cleaned_q = re.sub(r"[\x00-\x1f\x7f]", "", q).strip()
    logger.info("Search request: q='%s'", cleaned_q)
    if not cleaned_q:
        return {"results": []}

    import yfinance as yf

    results = []
    try:
        search = yf.Search(cleaned_q, max_results=8)
        raw_results = getattr(search, "quotes", [])

        for r in raw_results:
            symbol = r.get("symbol", "")
            name = r.get("longname") or r.get("shortname") or symbol
            exchange = r.get("exchange", "")
            quote_type = r.get("quoteType", "")
            exch_disp = r.get("exchDisp", "").lower()

            results.append({
                "symbol": symbol,
                "name": name,
                "exchange": exchange,
                "type": quote_type,
                "_is_jp": (
                    symbol.upper().endswith((".T", ".O"))
                    or exchange.upper() in ("JPX", "TYO", "OSA", "TSE")
                    or any(kw in exch_disp for kw in ("tokyo", "osaka", "nagoya", "sapporo", "fukuoka", "jpx"))
                ),
            })

        results.sort(key=lambda x: x.get("_is_jp", False), reverse=True)
        for r in results:
            r.pop("_is_jp", None)

    except Exception as exc:
        logger.error("yfinance search failed for '%s': %s", cleaned_q, type(exc).__name__)

    if re.match(r"^\d[0-9A-Za-z]\d[0-9A-Za-z]$", cleaned_q):
        jp_code = cleaned_q.upper()
        found_jp = any(r["symbol"] == f"{jp_code}.T" for r in results)
        if not found_jp:
            results.insert(0, {
                "symbol": f"{jp_code}.T",
                "name": f"日本株 {jp_code}",
                "exchange": "TSE",
                "type": "EQUITY",
            })

    is_cjk = bool(re.search(r"[\u3000-\u30ff\u4e00-\u9faf]", cleaned_q))
    if not results and is_cjk:
        results.append({
            "symbol": "NOTICE",
            "name": "日本語名での検索は制限があります。英語の会社名や4桁の銘柄コードをお試しください。",
            "exchange": "HELP",
            "type": "HINT",
        })

    logger.info("Found %d search results for '%s'", len(results), cleaned_q)
    return {"results": results}
