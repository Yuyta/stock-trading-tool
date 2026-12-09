import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

import db_models
from database import get_db
from models import HoldingCreate, HoldingOut, HoldingUpdate, PortfolioOut
from routers.deps import require_csrf_if_cookie, require_current_user
from routers.insights import _check_rate_limit
from services.latest_analysis import latest_analyses
from services.portfolio import portfolio_totals, value_holding
from services.price_data import get_daily_closes, latest_close

router = APIRouter(prefix="/api/portfolio", tags=["portfolio"])

Holding = db_models.Holding
MAX_HOLDINGS = 50


def _holding_dict(h: db_models.Holding) -> dict:
    return {
        "id": h.id,
        "symbol": h.symbol,
        "symbol_name": h.symbol_name,
        "quantity": h.quantity,
        "avg_cost": h.avg_cost,
        "acquired_on": h.acquired_on,
        "note": h.note,
        "created_at": h.created_at,
    }


def _latest_for(entries: list) -> dict | None:
    """スタイルを問わず最も新しい分析。"""
    return max(entries, key=lambda e: e["created_at"]) if entries else None


def _value(db: Session, user_id: uuid.UUID, holdings: list[db_models.Holding], fetch_prices: bool = True) -> list[dict]:
    symbols = {h.symbol for h in holdings}
    closes = get_daily_closes(symbols, date.today() - timedelta(days=14)) if fetch_prices and symbols else {}
    latest = latest_analyses(db, user_id, symbols)
    return [
        value_holding(_holding_dict(h), latest_close(closes.get(h.symbol)), _latest_for(latest.get(h.symbol, [])))
        for h in holdings
    ]


def _get_owned(db: Session, holding_id: uuid.UUID, user_id: uuid.UUID) -> db_models.Holding:
    holding = db.query(Holding).filter(Holding.id == holding_id, Holding.user_id == user_id).first()
    if not holding:
        raise HTTPException(status_code=404, detail="保有銘柄が見つかりません")
    return holding


@router.get("", response_model=PortfolioOut)
def get_portfolio(
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    """保有銘柄と評価損益。現在値は直近の終値（取得できなければ最新の分析時の株価）を使う。"""
    _check_rate_limit(f"portfolio:{current_user.id}", limit=20)
    holdings = (
        db.query(Holding)
        .filter(Holding.user_id == current_user.id)
        .order_by(Holding.symbol.asc(), Holding.created_at.asc())
        .all()
    )
    valued = _value(db, current_user.id, holdings)
    return PortfolioOut(holdings=valued, totals=portfolio_totals(valued))


@router.post("/holdings", response_model=HoldingOut, status_code=status.HTTP_201_CREATED)
def add_holding(
    payload: HoldingCreate,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    if db.query(Holding).filter(Holding.user_id == current_user.id).count() >= MAX_HOLDINGS:
        raise HTTPException(status_code=400, detail=f"保有銘柄は{MAX_HOLDINGS}件まで登録できます")
    holding = Holding(user_id=current_user.id, **payload.model_dump())
    db.add(holding)
    db.commit()
    db.refresh(holding)
    return _value(db, current_user.id, [holding])[0]


@router.patch("/holdings/{holding_id}", response_model=HoldingOut)
def update_holding(
    holding_id: uuid.UUID,
    payload: HoldingUpdate,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    holding = _get_owned(db, holding_id, current_user.id)
    for field in payload.model_fields_set:
        value = getattr(payload, field)
        if field in ("quantity", "avg_cost") and value is None:
            raise HTTPException(status_code=422, detail="株数・取得単価は空にできません")
        setattr(holding, field, value)
    db.commit()
    db.refresh(holding)
    return _value(db, current_user.id, [holding])[0]


@router.delete("/holdings/{holding_id}")
def delete_holding(
    holding_id: uuid.UUID,
    _: None = Depends(require_csrf_if_cookie),
    current_user: db_models.User = Depends(require_current_user),
    db: Session = Depends(get_db),
):
    holding = _get_owned(db, holding_id, current_user.id)
    db.delete(holding)
    db.commit()
    return {"status": "success"}
