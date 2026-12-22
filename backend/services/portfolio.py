"""保有銘柄の評価損益の計算（DB・ネットワークに依存しない純粋関数）。"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional, Sequence

from services.performance import classify_signal, exchange_date
from services.splits import Split, split_factor


def currency_of(symbol: str) -> str:
    return "JPY" if symbol.upper().endswith(".T") else "USD"


def _round(value: Optional[float], digits: int = 2) -> Optional[float]:
    return None if value is None else round(value, digits)


def value_holding(
    holding: Dict[str, Any],
    close: Optional[tuple[date, float]],
    latest: Optional[Dict[str, Any]],
    splits: Sequence[Split] = (),
) -> Dict[str, Any]:
    """1ロット分の評価。close は (日付, 終値)、latest は最新の分析（latest_analyses の要素）。

    株数・取得単価を入力した後や、最新の分析より後に株式分割があれば、今の株数基準に換算する。
    """
    symbol = holding["symbol"]
    basis_at = holding.get("basis_at") or holding["created_at"]
    factor = split_factor(splits, exchange_date(symbol, basis_at)) if splits else 1.0
    quantity = float(holding["quantity"]) * factor
    avg_cost = float(holding["avg_cost"]) / factor
    cost_basis = quantity * avg_cost
    analysis_factor = (
        split_factor(splits, exchange_date(symbol, latest["created_at"])) if splits and latest else 1.0
    )

    current_price: Optional[float] = None
    price_date: Optional[date] = None
    price_source: Optional[str] = None
    if close is not None:
        price_date, current_price = close
        price_source = "close"
    elif latest and latest.get("price"):
        current_price = float(latest["price"]) / analysis_factor
        price_source = "analysis"

    market_value = unrealized_pl = unrealized_pl_pct = None
    if current_price is not None:
        market_value = quantity * current_price
        unrealized_pl = market_value - cost_basis
        unrealized_pl_pct = unrealized_pl / cost_basis * 100.0 if cost_basis else None

    stop_base = float(latest["stop_base"]) / analysis_factor if latest and latest.get("stop_base") else None
    stop_distance_pct = None
    if stop_base and current_price:
        stop_distance_pct = (current_price - stop_base) / current_price * 100.0

    alerts: List[str] = []
    if stop_distance_pct is not None and stop_distance_pct <= 0:
        alerts.append("損切り目安を下回っています")
    if latest and classify_signal(latest.get("signal", "")) == "avoid":
        alerts.append("最新の分析は「見送り・売り」判定です")

    return {
        **{k: v for k, v in holding.items() if k != "basis_at"},
        "quantity": _round(quantity, 6),
        "avg_cost": _round(avg_cost, 4),
        "split_factor": factor,
        "currency": currency_of(symbol),
        "cost_basis": _round(cost_basis),
        "current_price": _round(current_price, 4),
        "price_date": price_date,
        "price_source": price_source,
        "market_value": _round(market_value),
        "unrealized_pl": _round(unrealized_pl),
        "unrealized_pl_pct": _round(unrealized_pl_pct),
        "latest_signal": latest.get("signal") if latest else None,
        "latest_trade_style": latest.get("trade_style") if latest else None,
        "latest_analysis_at": latest.get("created_at") if latest else None,
        "stop_base": _round(stop_base, 4),
        "stop_distance_pct": _round(stop_distance_pct),
        "alerts": alerts,
    }


def portfolio_totals(valued: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """通貨ごとの合計（円とドルは合算しない）。評価額は現在値が分かるロットだけで計算する。"""
    totals: Dict[str, Dict[str, Any]] = {}
    for h in valued:
        t = totals.setdefault(h["currency"], {
            "currency": h["currency"], "cost_basis": 0.0, "priced_cost": 0.0, "market_value": 0.0,
            "priced_count": 0, "holding_count": 0,
        })
        t["holding_count"] += 1
        t["cost_basis"] += h["cost_basis"]
        if h["market_value"] is not None:
            t["priced_count"] += 1
            t["priced_cost"] += h["cost_basis"]
            t["market_value"] += h["market_value"]

    result = []
    for currency in sorted(totals):
        t = totals[currency]
        has_price = t["priced_count"] > 0
        pl = t["market_value"] - t["priced_cost"] if has_price else None
        result.append({
            "currency": currency,
            "cost_basis": round(t["cost_basis"], 2),
            "market_value": round(t["market_value"], 2) if has_price else None,
            "unrealized_pl": round(pl, 2) if pl is not None else None,
            "unrealized_pl_pct": round(pl / t["priced_cost"] * 100.0, 2) if pl is not None and t["priced_cost"] else None,
            "priced_count": t["priced_count"],
            "holding_count": t["holding_count"],
        })
    return result
