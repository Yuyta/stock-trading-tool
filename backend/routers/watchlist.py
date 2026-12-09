import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import db_models
from database import get_db
from models import WatchlistCreate, WatchlistItemOut
from routers.deps import require_csrf_if_cookie, require_current_user
from services.latest_analysis import latest_analyses

router = APIRouter(prefix="/api/watchlist", tags=["watchlist"])

Item = db_models.WatchlistItem

# 一括再分析を Vercel の 120 秒制限・分析 API のレート制限（20回/分）内で回せる程度に抑える
MAX_WATCHLIST_ITEMS = 20


def _to_out(item: db_models.WatchlistItem, latest: list) -> WatchlistItemOut:
    return WatchlistItemOut(
        id=item.id,
        symbol=item.symbol,
        symbol_name=item.symbol_name,
        created_at=item.created_at,
        latest=latest,
    )


@router.get("", response_model=List[WatchlistItemOut])
def list_watchlist(
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    items = db.query(Item).filter(Item.user_id == current_user.id).order_by(Item.created_at.asc()).all()
    latest = latest_analyses(db, current_user.id, [i.symbol for i in items])
    return [_to_out(item, latest.get(item.symbol, [])) for item in items]


@router.post("", response_model=WatchlistItemOut, status_code=status.HTTP_201_CREATED)
def add_watchlist_item(
    payload: WatchlistCreate,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    exists = db.query(Item).filter(Item.user_id == current_user.id, Item.symbol == payload.symbol).first()
    if exists:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="すでにウォッチリストに登録されています")
    count = db.query(Item).filter(Item.user_id == current_user.id).count()
    if count >= MAX_WATCHLIST_ITEMS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"ウォッチリストに登録できるのは{MAX_WATCHLIST_ITEMS}銘柄までです",
        )

    item = Item(user_id=current_user.id, symbol=payload.symbol, symbol_name=payload.symbol_name)
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="すでにウォッチリストに登録されています")
    db.refresh(item)
    latest = latest_analyses(db, current_user.id, [item.symbol])
    return _to_out(item, latest.get(item.symbol, []))


@router.delete("/{item_id}")
def delete_watchlist_item(
    item_id: uuid.UUID,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    item = db.query(Item).filter(Item.id == item_id, Item.user_id == current_user.id).first()
    if not item:
        raise HTTPException(status_code=404, detail="ウォッチリストの銘柄が見つかりません")
    db.delete(item)
    db.commit()
    return {"status": "success"}
