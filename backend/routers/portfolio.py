import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

import db_models
from database import get_db
from models import HoldingCreate, HoldingOut, HoldingUpdate, PortfolioOut
from routers.deps import require_csrf_if_cookie, require_current_user
from routers.insights import _check_rate_limit
from services.latest_analysis import latest_analyses
from services.portfolio import portfolio_totals, value_holding
from services.performance import exchange_date
from services.price_data import DailyPrices, get_daily_prices, latest_close
from services.splits import split_factor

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
        "basis_at": h.basis_at,
    }


def _latest_for(entries: list) -> dict | None:
    """スタイルを問わず最も新しい分析。"""
    return max(entries, key=lambda e: e["created_at"]) if entries else None


def _prices(holdings: list[db_models.Holding], analyzed_at: list[datetime]) -> dict[str, DailyPrices]:
    """直近の終値と、株数の入力時・分析時から今日までの株式分割を取得する。"""
    if not holdings:
        return {}
    since = [(h.basis_at or h.created_at).date() for h in holdings] + [t.date() for t in analyzed_at]
    return get_daily_prices({h.symbol for h in holdings}, min([date.today() - timedelta(days=14), *since]))


def _value(db: Session, user_id: uuid.UUID, holdings: list[db_models.Holding]) -> list[dict]:
    analyses = latest_analyses(db, user_id, {h.symbol for h in holdings})
    latest = {symbol: _latest_for(entries) for symbol, entries in analyses.items()}
    prices = _prices(holdings, [entry["created_at"] for entry in latest.values() if entry])
    return [
        value_holding(
            _holding_dict(h),
            latest_close(prices.get(h.symbol)),
            latest.get(h.symbol),
            prices[h.symbol].splits if h.symbol in prices else (),
        )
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
    holding = Holding(user_id=current_user.id, basis_at=datetime.now(timezone.utc), **payload.model_dump())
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
    amounts = payload.model_fields_set & {"quantity", "avg_cost"}
    if any(getattr(payload, field) is None for field in amounts):
        raise HTTPException(status_code=422, detail="株数・取得単価は空にできません")
    if amounts:
        if len(amounts) == 1:
            # 片方だけの変更では、残る方も今の株数基準に直してから基準日を進める
            prices = _prices([holding], []).get(holding.symbol)
            basis = exchange_date(holding.symbol, holding.basis_at or holding.created_at)
            factor = split_factor(prices.splits, basis) if prices else 1.0
            holding.quantity, holding.avg_cost = holding.quantity * factor, holding.avg_cost / factor
        holding.basis_at = datetime.now(timezone.utc)
    for field in payload.model_fields_set:
        setattr(holding, field, getattr(payload, field))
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
