"""銘柄ごと・投資スタイルごとの最新の分析を引く（ウォッチリスト・保有銘柄で共用）。"""

from __future__ import annotations

import uuid
from typing import Any, Dict, Iterable, List, Tuple

from sqlalchemy.orm import Session, defer

import db_models
from services.history_metrics import load_metrics, metrics_from_result_json

History = db_models.AnalysisHistory

# 1回の問い合わせで読む履歴の上限（result_json は読まない）
_SCAN_LIMIT = 1000


def latest_analyses(db: Session, user_id: uuid.UUID, symbols: Iterable[str]) -> Dict[str, List[Dict[str, Any]]]:
    """{symbol: [スタイルごとの最新分析 dict（新しい順）]} を返す。"""
    wanted = list({s for s in symbols if s})
    if not wanted:
        return {}
    rows = (
        db.query(History)
        .options(defer(History.result_json))
        .filter(History.user_id == user_id, History.symbol.in_(wanted))
        .order_by(History.created_at.desc())
        .limit(_SCAN_LIMIT)
        .all()
    )
    seen: set[Tuple[str, str]] = set()
    result: Dict[str, List[Dict[str, Any]]] = {s: [] for s in wanted}
    for row in rows:
        key = (row.symbol, row.trade_style)
        if key in seen:
            continue
        seen.add(key)
        metrics = load_metrics(row.metrics_json)
        if metrics is None:
            metrics = metrics_from_result_json(row.result_json)
        result[row.symbol].append({
            "history_id": row.id,
            "trade_style": row.trade_style,
            "signal": row.signal,
            "score_pct": metrics.get("score_pct"),
            "price": metrics.get("price"),
            "stop_base": metrics.get("stop_base"),
            "created_at": row.created_at,
        })
    return result
