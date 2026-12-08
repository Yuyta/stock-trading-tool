import uuid
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

import db_models
from database import get_db
from models import HistoryCreate, HistoryOut
from routers.deps import require_csrf_if_cookie, require_current_user

router = APIRouter(prefix="/api", tags=["history"])

_SORT_COLUMNS = {
    "created_at": db_models.AnalysisHistory.created_at,
    "symbol": db_models.AnalysisHistory.symbol,
    "symbol_name": db_models.AnalysisHistory.symbol_name,
    "total_score": db_models.AnalysisHistory.total_score,
}


@router.post("/history", response_model=HistoryOut)
def save_history(
    history: HistoryCreate,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    new_history = db_models.AnalysisHistory(
        user_id=current_user.id,
        symbol=history.symbol,
        symbol_name=history.symbol_name,
        trade_style=history.trade_style,
        signal=history.signal,
        total_score=history.total_score,
        max_score=history.max_score,
        analysis_mode=history.analysis_mode,
        result_json=history.result_json,
    )
    db.add(new_history)
    db.commit()
    db.refresh(new_history)
    return new_history


@router.get("/history", response_model=List[HistoryOut])
def get_histories(
    symbol: Optional[str] = Query(default=None, max_length=50),
    sort_by: Literal["created_at", "symbol", "symbol_name", "total_score"] = "created_at",
    order: Literal["asc", "desc"] = "desc",
    limit: int = Query(default=100, ge=1, le=500),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(db_models.AnalysisHistory).filter(
        db_models.AnalysisHistory.user_id == current_user.id
    )

    if symbol:
        cleaned = symbol.strip()
        if cleaned:
            # LIKE のワイルドカード（% _）をエスケープし、入力を文字列リテラルとして検索する
            escaped = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = f"%{escaped}%"
            query = query.filter(
                or_(
                    db_models.AnalysisHistory.symbol.ilike(pattern, escape="\\"),
                    db_models.AnalysisHistory.symbol_name.ilike(pattern, escape="\\"),
                )
            )

    attr = _SORT_COLUMNS.get(sort_by, db_models.AnalysisHistory.created_at)
    query = query.order_by(attr.desc() if order == "desc" else attr.asc())
    return query.limit(limit).all()


@router.delete("/history/{history_id}")
def delete_history(
    history_id: uuid.UUID,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    db_history = db.query(db_models.AnalysisHistory).filter(
        db_models.AnalysisHistory.id == history_id,
        db_models.AnalysisHistory.user_id == current_user.id,
    ).first()

    if not db_history:
        raise HTTPException(status_code=404, detail="履歴が見つかりません")

    db.delete(db_history)
    db.commit()
    return {"status": "success", "message": "履歴を削除しました"}
