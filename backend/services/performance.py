"""シグナルの答え合わせ（分析後の値動きによる成績集計）。

DB やネットワークに依存しない純粋関数だけを置き、テストしやすくしている。
"""

from __future__ import annotations

import math
import statistics
from bisect import bisect_right
from datetime import date, datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

import pandas as pd

# 投資スタイルごとの評価期間（営業日）。長期は 60/120 日だとデータが溜まるまで評価できないため 20/60 日にしている。
HORIZONS: Dict[str, List[int]] = {
    "day": [1, 3],
    "swing": [5, 20],
    "long_hold": [20, 60],
}

GROUPS = (
    ("strong_buy", "強い買い"),
    ("buy", "買い"),
    ("hold", "様子見"),
    ("avoid", "見送り・売り"),
)

# 「当たり」の定義: 買い系は上昇、見送り系は下落（見送って正解）。様子見は勝敗を付けない。
_WIN_RULE: Dict[str, Optional[Callable[[float], bool]]] = {
    "strong_buy": lambda r: r > 0,
    "buy": lambda r: r > 0,
    "hold": None,
    "avoid": lambda r: r < 0,
}


def classify_signal(signal: str) -> str:
    s = (signal or "").strip()
    if s.startswith("Strong Buy"):
        return "strong_buy"
    if s.startswith("Buy"):
        return "buy"
    if s.startswith("Hold"):
        return "hold"
    return "avoid"


def exchange_tz(symbol: str) -> str:
    return "Asia/Tokyo" if symbol.upper().endswith(".T") else "America/New_York"


def exchange_date(symbol: str, moment: datetime) -> date:
    ts = pd.Timestamp(moment)
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    return ts.tz_convert(exchange_tz(symbol)).date()


def _finite(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) and f > 0 else None


def evaluate_returns(
    *,
    symbol: str,
    created_at: datetime,
    analysis_price: Optional[float],
    closes: pd.Series,
    horizons: Sequence[int],
    as_of: datetime,
) -> Optional[Dict[str, Any]]:
    """分析日から各営業日数後のリターン(%)を返す。基準日のデータがなければ None。

    当日の終値はまだ確定していない可能性があるため、as_of の取引所日付以降の行は使わない。
    """
    today = exchange_date(symbol, as_of)
    closes = closes[[d < today for d in closes.index]] if len(closes) else closes
    dates = list(closes.index)
    if not dates:
        return None
    base_idx = bisect_right(dates, exchange_date(symbol, created_at)) - 1
    if base_idx < 0:
        return None
    base_price = _finite(analysis_price) or _finite(float(closes.iloc[base_idx]))
    if base_price is None:
        return None

    returns: Dict[int, Optional[float]] = {}
    for h in horizons:
        idx = base_idx + h
        if idx < len(dates):
            returns[h] = round((float(closes.iloc[idx]) / base_price - 1.0) * 100.0, 2)
        else:
            returns[h] = None
    return {"base_price": base_price, "returns": returns}


def _stats(values: List[float], group: str) -> Dict[str, Any]:
    if not values:
        return {"evaluated": 0, "win_rate": None, "avg_return": None, "median_return": None, "best": None, "worst": None}
    rule = _WIN_RULE[group]
    win_rate = round(sum(1 for v in values if rule(v)) / len(values) * 100.0, 1) if rule else None
    return {
        "evaluated": len(values),
        "win_rate": win_rate,
        "avg_return": round(statistics.fmean(values), 2),
        "median_return": round(statistics.median(values), 2),
        "best": round(max(values), 2),
        "worst": round(min(values), 2),
    }


def dedupe_daily(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """同じ銘柄を同じ取引日に何度も分析した場合は、最新の1件だけを数える（新しい順で返す）。"""
    seen = set()
    result = []
    for row in sorted(rows, key=lambda r: r["created_at"], reverse=True):
        key = (row["symbol"], exchange_date(row["symbol"], row["created_at"]))
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def compute_performance(
    rows: Sequence[Dict[str, Any]],
    closes_by_symbol: Dict[str, pd.Series],
    horizons: Sequence[int],
    *,
    as_of: Optional[datetime] = None,
    item_limit: int = 50,
    extra_groups: Optional[Dict[str, Callable[[Dict[str, Any]], bool]]] = None,
) -> Dict[str, Any]:
    """履歴の行（id, symbol, symbol_name, signal, created_at, metrics）から成績を集計する。

    extra_groups: {グループキー: 行を含めるかの判定関数}。マイスコア等の追加集計用（勝敗は買い基準）。
    """
    as_of = as_of or datetime.now(timezone.utc)
    group_values: Dict[str, Dict[int, List[float]]] = {key: {h: [] for h in horizons} for key, _ in GROUPS}
    group_counts: Dict[str, int] = {key: 0 for key, _ in GROUPS}
    extra_values: Dict[str, Dict[int, List[float]]] = {key: {h: [] for h in horizons} for key in (extra_groups or {})}
    extra_counts: Dict[str, int] = {key: 0 for key in (extra_groups or {})}
    items: List[Dict[str, Any]] = []
    missing_symbols = set()

    for row in dedupe_daily(rows):
        closes = closes_by_symbol.get(row["symbol"])
        group = classify_signal(row["signal"])
        group_counts[group] += 1
        for key, predicate in (extra_groups or {}).items():
            if predicate(row):
                extra_counts[key] += 1

        evaluation = None
        if closes is None:
            missing_symbols.add(row["symbol"])
        else:
            metrics = row.get("metrics") or {}
            evaluation = evaluate_returns(
                symbol=row["symbol"],
                created_at=row["created_at"],
                analysis_price=metrics.get("price"),
                closes=closes,
                horizons=horizons,
                as_of=as_of,
            )
        if evaluation:
            for h, value in evaluation["returns"].items():
                if value is None:
                    continue
                group_values[group][h].append(value)
                for key, predicate in (extra_groups or {}).items():
                    if predicate(row):
                        extra_values[key][h].append(value)

        if len(items) < item_limit:
            items.append({
                "history_id": row["id"],
                "symbol": row["symbol"],
                "symbol_name": row.get("symbol_name"),
                "signal": row["signal"],
                "group": group,
                "created_at": row["created_at"],
                "base_price": evaluation["base_price"] if evaluation else None,
                "returns": [
                    {"horizon": h, "return_pct": evaluation["returns"].get(h) if evaluation else None}
                    for h in horizons
                ],
            })

    groups = [
        {
            "group": key,
            "label": label,
            "count": group_counts[key],
            "results": [{"horizon": h, **_stats(group_values[key][h], key)} for h in horizons],
        }
        for key, label in GROUPS
    ]
    extras = {
        key: {
            "count": extra_counts[key],
            "results": [{"horizon": h, **_stats(extra_values[key][h], "buy")} for h in horizons],
        }
        for key in (extra_groups or {})
    }
    return {
        "groups": groups,
        "extra_groups": extras,
        "items": items,
        "missing_symbols": sorted(missing_symbols),
    }
