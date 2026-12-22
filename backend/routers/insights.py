from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, defer

import db_models
from database import get_db
from models import PerformanceResponse
from rate_limiter import rate_limiter
from routers.deps import require_current_user
from services.history_metrics import load_metrics, metrics_from_result_json
from services.performance import HORIZONS, benchmark_of, compute_performance, exchange_date
from services.preferences import my_score_filter
from services.price_data import get_daily_prices

router = APIRouter(prefix="/api/insights", tags=["insights"])

History = db_models.AnalysisHistory

# Render 無料枠のメモリと Yahoo のレート制限を考慮した上限
MAX_HISTORIES = 300
MAX_SYMBOLS = 40


def _check_rate_limit(key: str, limit: int) -> None:
    allowed, retry_after = rate_limiter.check_and_record(key, limit=limit, window_seconds=60)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="リクエストが多すぎます。少し待ってから再度お試しください。",
            headers={"Retry-After": str(retry_after)},
        )


def _row_metrics(row: db_models.AnalysisHistory):
    metrics = load_metrics(row.metrics_json)
    return metrics if metrics is not None else metrics_from_result_json(row.result_json)


@router.get("/performance", response_model=PerformanceResponse)
def get_performance(
    trade_style: Literal["long_hold", "swing", "day"] = "swing",
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    """保存済みの分析について、その後の株価でシグナルの成績を集計する。"""
    _check_rate_limit(f"performance:{current_user.id}", limit=10)

    rows = (
        db.query(History)
        .options(defer(History.result_json))
        .filter(History.user_id == current_user.id, History.trade_style == trade_style)
        .order_by(History.created_at.desc())
        .limit(MAX_HISTORIES)
        .all()
    )

    symbols: list[str] = []
    for row in rows:
        if row.symbol not in symbols:
            symbols.append(row.symbol)
    truncated = len(symbols) > MAX_SYMBOLS
    target_symbols = set(symbols[:MAX_SYMBOLS])

    records = [
        {
            "id": row.id,
            "symbol": row.symbol,
            "symbol_name": row.symbol_name,
            "signal": row.signal,
            "created_at": row.created_at,
            "metrics": _row_metrics(row),
        }
        for row in rows
        if row.symbol in target_symbols
    ]

    horizons = HORIZONS[trade_style]
    prices = {}
    if records:
        start = min(exchange_date(r["symbol"], r["created_at"]) for r in records) - timedelta(days=7)
        benchmarks = {b for b in map(benchmark_of, target_symbols) if b}
        prices = get_daily_prices(target_symbols | benchmarks, start)

    my_score = my_score_filter(db, current_user.id)
    extra = {"my_score": my_score.predicate} if my_score else None
    result = compute_performance(
        records,
        {symbol: p.closes for symbol, p in prices.items()},
        horizons,
        extra_groups=extra,
        splits_by_symbol={symbol: p.splits for symbol, p in prices.items()},
    )
    my_score_result = None
    if my_score:
        my_score_result = {"threshold": my_score.threshold, **result["extra_groups"]["my_score"]}

    return PerformanceResponse(
        trade_style=trade_style,
        horizons=horizons,
        analyzed_count=len(records),
        symbol_count=len(target_symbols),
        truncated=truncated,
        missing_symbols=result["missing_symbols"],
        overall=result["overall"],
        range_accuracy=result["range_accuracy"],
        groups=result["groups"],
        items=result["items"],
        my_score=my_score_result,
    )
