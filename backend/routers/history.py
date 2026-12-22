import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session, defer

import db_models
from database import get_db
from models import (
    HistoryAnnotate,
    HistoryComparison,
    HistoryCreate,
    HistoryDetail,
    HistorySaveResponse,
    HistorySummary,
    HistoryTimelinePoint,
)
from routers.deps import require_csrf_if_cookie, require_current_user
from services.history_metrics import (
    build_comparison,
    dump_metrics,
    load_metrics,
    metrics_from_result_json,
    stored_splits,
)
from services.performance import exchange_date
from services.splits import clean_splits, split_factor

router = APIRouter(prefix="/api", tags=["history"])

History = db_models.AnalysisHistory

_SORT_COLUMNS = {
    "created_at": History.created_at,
    "symbol": History.symbol,
    "symbol_name": History.symbol_name,
    "total_score": History.total_score,
}

# 一覧・比較用のクエリでは result_json（約18KB）を DB から読み出さない
_WITHOUT_RESULT_JSON = defer(History.result_json)


def _metrics_of(row: db_models.AnalysisHistory) -> Dict[str, Any]:
    """行の指標を返す。未補完の古い行は result_json から算出する（その行だけ読み出しが発生する）。"""
    metrics = load_metrics(row.metrics_json)
    if metrics is None:
        metrics = metrics_from_result_json(row.result_json)
    return metrics


def _find_previous(
    db: Session,
    user_id: uuid.UUID,
    symbol: str,
    trade_style: str,
    before: Optional[datetime] = None,
    exclude_id: Optional[uuid.UUID] = None,
) -> Optional[db_models.AnalysisHistory]:
    query = (
        db.query(History)
        .options(_WITHOUT_RESULT_JSON)
        .filter(
            History.user_id == user_id,
            History.symbol == symbol,
            History.trade_style == trade_style,
        )
    )
    if before is not None:
        query = query.filter(History.created_at <= before)
    if exclude_id is not None:
        query = query.filter(History.id != exclude_id)
    return query.order_by(History.created_at.desc()).first()


def _escape_like(value: str) -> str:
    """LIKE のワイルドカード（% _）をエスケープし、入力を文字列リテラルとして検索する。"""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _comparison(
    previous: Optional[db_models.AnalysisHistory],
    current_signal: str,
    current_metrics: Dict[str, Any],
) -> Optional[HistoryComparison]:
    if previous is None:
        return None
    return HistoryComparison(
        **build_comparison(
            previous_id=previous.id,
            previous_created_at=previous.created_at,
            previous_signal=previous.signal,
            current_signal=current_signal,
            previous_metrics=_metrics_of(previous),
            current_metrics=current_metrics,
            symbol=previous.symbol,
        )
    )


@router.post("/history", response_model=HistorySaveResponse)
def save_history(
    history: HistoryCreate,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    metrics = metrics_from_result_json(history.result_json)
    # 追加前に直前の分析を探す（今回の行と取り違えないため）
    previous = _find_previous(db, current_user.id, history.symbol, history.trade_style)
    comparison = _comparison(previous, history.signal, metrics)

    # id と作成日時をアプリ側で決めておき、commit 後に行全体（result_json を含む）を再読込しない
    new_id = uuid.uuid4()
    created_at = datetime.now(timezone.utc)
    db.add(
        History(
            id=new_id,
            user_id=current_user.id,
            symbol=history.symbol,
            symbol_name=history.symbol_name,
            trade_style=history.trade_style,
            signal=history.signal,
            total_score=history.total_score,
            max_score=history.max_score,
            analysis_mode=history.analysis_mode,
            result_json=history.result_json,
            metrics_json=dump_metrics(metrics),
            created_at=created_at,
        )
    )
    db.commit()

    return HistorySaveResponse(
        id=new_id,
        user_id=current_user.id,
        symbol=history.symbol,
        symbol_name=history.symbol_name,
        trade_style=history.trade_style,
        signal=history.signal,
        total_score=history.total_score,
        max_score=history.max_score,
        analysis_mode=history.analysis_mode,
        created_at=created_at,
        comparison=comparison,
    )


@router.get("/history", response_model=List[HistorySummary])
def get_histories(
    symbol: Optional[str] = Query(default=None, max_length=50),
    tag: Optional[str] = Query(default=None, max_length=30),
    sort_by: Literal["created_at", "symbol", "symbol_name", "total_score"] = "created_at",
    order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=100, ge=1, le=500),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(History)
        .options(_WITHOUT_RESULT_JSON, defer(History.metrics_json))
        .filter(History.user_id == current_user.id)
    )

    if symbol:
        cleaned = symbol.strip()
        if cleaned:
            pattern = f"%{_escape_like(cleaned)}%"
            query = query.filter(
                or_(
                    History.symbol.ilike(pattern, escape="\\"),
                    History.symbol_name.ilike(pattern, escape="\\"),
                    History.note.ilike(pattern, escape="\\"),
                )
            )

    if tag and tag.strip():
        # tags は JSON 配列文字列なので、"タグ"（引用符込み）を部分文字列として探して完全一致させる
        encoded = json.dumps(tag.strip().lstrip("#").strip(), ensure_ascii=False)
        query = query.filter(History.tags.like(f"%{_escape_like(encoded)}%", escape="\\"))

    attr = _SORT_COLUMNS.get(sort_by, History.created_at)
    query = query.order_by(attr.desc() if order == "desc" else attr.asc())
    return query.limit(limit).all()


@router.get("/history/timeline", response_model=List[HistoryTimelinePoint])
def get_history_timeline(
    symbol: str = Query(..., min_length=1, max_length=32),
    trade_style: Optional[Literal["long_hold", "swing", "day"]] = None,
    limit: int = Query(default=60, ge=1, le=200),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    """銘柄ごとのスコア・株価の推移（古い順）。株価は株式分割後の基準にそろえる。"""
    query = (
        db.query(History)
        .options(_WITHOUT_RESULT_JSON)
        .filter(History.user_id == current_user.id, History.symbol == symbol.strip().upper())
    )
    if trade_style:
        query = query.filter(History.trade_style == trade_style)
    rows = query.order_by(History.created_at.desc()).limit(limit).all()

    entries = [(row, _metrics_of(row)) for row in reversed(rows)]
    splits = clean_splits(split for _, metrics in entries for split in stored_splits(metrics))

    points = []
    for row, metrics in entries:
        price = metrics.get("price")
        if price and splits:
            price = round(price / split_factor(splits, exchange_date(row.symbol, row.created_at)), 4)
        points.append(
            HistoryTimelinePoint(
                id=row.id,
                created_at=row.created_at,
                signal=row.signal,
                trade_style=row.trade_style,
                score_pct=metrics.get("score_pct"),
                price=price,
                rsi=metrics.get("rsi"),
            )
        )
    return points


@router.get("/history/{history_id}", response_model=HistoryDetail)
def get_history_detail(
    history_id: uuid.UUID,
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    row = db.query(History).filter(
        History.id == history_id,
        History.user_id == current_user.id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="履歴が見つかりません")

    previous = _find_previous(
        db,
        current_user.id,
        row.symbol,
        row.trade_style,
        before=row.created_at,
        exclude_id=row.id,
    )
    detail = HistoryDetail.model_validate(row)
    detail.comparison = _comparison(previous, row.signal, _metrics_of(row))
    return detail


@router.patch("/history/{history_id}", response_model=HistorySummary)
def annotate_history(
    history_id: uuid.UUID,
    payload: HistoryAnnotate,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    """履歴にメモ・タグを付ける（送られた項目だけ更新する）。"""
    row = (
        db.query(History)
        .options(_WITHOUT_RESULT_JSON, defer(History.metrics_json))
        .filter(History.id == history_id, History.user_id == current_user.id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="履歴が見つかりません")

    if "note" in payload.model_fields_set:
        row.note = payload.note or None
    if "tags" in payload.model_fields_set:
        row.tags = json.dumps(payload.tags, ensure_ascii=False) if payload.tags else None
    db.commit()
    return HistorySummary.model_validate(row)


@router.delete("/history/{history_id}")
def delete_history(
    history_id: uuid.UUID,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    db_history = (
        db.query(History)
        .options(_WITHOUT_RESULT_JSON)
        .filter(History.id == history_id, History.user_id == current_user.id)
        .first()
    )

    if not db_history:
        raise HTTPException(status_code=404, detail="履歴が見つかりません")

    db.delete(db_history)
    db.commit()
    return {"status": "success", "message": "履歴を削除しました"}
