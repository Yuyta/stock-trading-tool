"""分析履歴から軽量な指標を抽出し、前回比較を組み立てる。

履歴の result_json（約18KB、大半がチャート用データ）を毎回 DB から読み出すと
Supabase 無料枠の Egress を圧迫するため、保存時に数百バイトの指標を `metrics_json` として切り出しておく。
result_json はクライアントから送られた値なので、型や長さは信用せずにここで丸める。
"""

from __future__ import annotations

import json
import logging
import math
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy.orm import Session

from services.performance import exchange_date
from services.splits import Split, clean_splits, split_factor

logger = logging.getLogger(__name__)

METRICS_VERSION = 2

# (キー, 表示名, スコアのフィールド名)
LAYER_DEFS = (
    ("fundamental", "ファンダメンタル", "sub_total"),
    ("technical", "テクニカル", "score"),
    ("qualitative", "ニュース", "score"),
    ("income", "配当・インカム", "score"),
    ("accumulation", "先回り検知", "score"),
)

_MAX_CONDITIONS = 20
_MAX_CONDITION_LEN = 100
_MAX_RANGES = 5


def _num(value: Any) -> Optional[float]:
    """有限の数値だけを float で返す（bool・NaN・文字列は None）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    f = float(value)
    return f if math.isfinite(f) else None


def _expected_ranges(risk: Dict[str, Any]) -> Dict[str, List[float]]:
    """予想レンジを {営業日数: [下限, 上限]} の形で取り出す（答え合わせ用）。"""
    raw = risk.get("expected_ranges")
    ranges: Dict[str, List[float]] = {}
    for item in raw[:_MAX_RANGES] if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        days, low, high = _num(item.get("horizon_days")), _num(item.get("low")), _num(item.get("high"))
        if days is not None and 0 < days <= 250 and low is not None and high is not None and 0 < low < high:
            ranges[str(int(days))] = [low, high]
    return ranges


def _split_events(result: Dict[str, Any]) -> List[List[Any]]:
    raw = result.get("splits")
    pairs = [(s.get("date"), s.get("ratio")) for s in raw if isinstance(s, dict)] if isinstance(raw, list) else []
    return [[day.isoformat(), ratio] for day, ratio in clean_splits(pairs)]


def stored_splits(metrics: Dict[str, Any]) -> List[Split]:
    """metrics に保存した株式分割。分割のない銘柄や古い履歴では空。"""
    raw = metrics.get("splits")
    return clean_splits(raw) if isinstance(raw, list) else []


def _section(result: Dict[str, Any], key: str) -> Dict[str, Any]:
    value = result.get(key)
    return value if isinstance(value, dict) else {}


def extract_metrics(result: Dict[str, Any]) -> Dict[str, Any]:
    """AnalysisResult 相当の dict から比較・推移用の指標を抜き出す。"""
    if not isinstance(result, dict):
        result = {}

    technical = _section(result, "technical")
    accumulation = _section(result, "accumulation")
    macro = _section(result, "macro")
    risk = _section(result, "risk")

    score_pct = _num(result.get("normalized_score"))
    if score_pct is None:
        total = _num(result.get("total_score"))
        max_score = _num(result.get("max_score"))
        if total is not None and max_score:
            score_pct = total / max_score * 100.0
    if score_pct is not None:
        score_pct = round(max(0.0, min(100.0, score_pct)), 1)

    layers: Dict[str, List[Optional[float]]] = {}
    for key, _label, field in LAYER_DEFS:
        section = _section(result, key)
        if not section:
            continue
        score = _num(section.get(field))
        max_score = _num(section.get("max_score"))
        if score is None:
            continue
        layers[key] = [round(score, 2), round(max_score, 2) if max_score is not None else None]

    raw_conditions = accumulation.get("triggered_conditions")
    conditions: List[str] = []
    if isinstance(raw_conditions, list):
        for item in raw_conditions:
            if isinstance(item, str) and item.strip():
                conditions.append(item.strip()[:_MAX_CONDITION_LEN])
            if len(conditions) >= _MAX_CONDITIONS:
                break

    macro_passed = macro.get("passed")

    metrics: Dict[str, Any] = {
        "v": METRICS_VERSION,
        "price": _num(technical.get("current_price")),
        "score_pct": score_pct,
        "rsi": _num(technical.get("rsi")),
        "layers": layers,
        "acc_conditions": conditions,
        "macro_passed": macro_passed if isinstance(macro_passed, bool) else None,
        # 損切り目安（保有銘柄の評価で使う）。v1 の行には無い
        "stop_base": _num(risk.get("trailing_stop_base")),
    }
    # 以下は該当するときだけ保存する（古い履歴の result_json には無い値なので METRICS_VERSION は変えない）
    ranges = _expected_ranges(risk)
    if ranges:
        metrics["ranges"] = ranges
    splits = _split_events(result)
    if splits:
        metrics["splits"] = splits
    return metrics


def metrics_from_result_json(result_json: Optional[str]) -> Dict[str, Any]:
    try:
        parsed = json.loads(result_json) if result_json else {}
    except (TypeError, ValueError):
        parsed = {}
    return extract_metrics(parsed if isinstance(parsed, dict) else {})


def load_metrics(metrics_json: Optional[str]) -> Optional[Dict[str, Any]]:
    """保存済みの metrics_json を読む。未保存・破損時は None。"""
    if not metrics_json:
        return None
    try:
        parsed = json.loads(metrics_json)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def dump_metrics(metrics: Dict[str, Any]) -> str:
    return json.dumps(metrics, ensure_ascii=False, separators=(",", ":"))


def _delta(current: Optional[float], previous: Optional[float], digits: int = 1) -> Optional[float]:
    if current is None or previous is None:
        return None
    return round(current - previous, digits)


def build_comparison(
    *,
    previous_id: Any,
    previous_created_at: Any,
    previous_signal: str,
    current_signal: str,
    previous_metrics: Dict[str, Any],
    current_metrics: Dict[str, Any],
    symbol: str = "",
) -> Dict[str, Any]:
    """前回の分析と今回の分析の差分を、HistoryComparison 相当の dict にする。

    前回の分析より後に株式分割があれば、前回の株価を今の株数基準に換算して比べる。
    """
    prev_price = _num(previous_metrics.get("price"))
    splits = stored_splits(current_metrics)
    factor = split_factor(splits, exchange_date(symbol, previous_created_at)) if splits else 1.0
    if prev_price is not None and factor != 1.0:
        prev_price = round(prev_price / factor, 4)
    curr_price = _num(current_metrics.get("price"))
    price_change_pct = None
    if prev_price and curr_price is not None:
        price_change_pct = round((curr_price - prev_price) / prev_price * 100.0, 2)

    prev_layers = previous_metrics.get("layers") if isinstance(previous_metrics.get("layers"), dict) else {}
    curr_layers = current_metrics.get("layers") if isinstance(current_metrics.get("layers"), dict) else {}
    layers = []
    for key, label, _field in LAYER_DEFS:
        prev = prev_layers.get(key)
        curr = curr_layers.get(key)
        if not isinstance(prev, list) and not isinstance(curr, list):
            continue
        prev_score = _num(prev[0]) if isinstance(prev, list) and prev else None
        curr_score = _num(curr[0]) if isinstance(curr, list) and curr else None
        max_score = None
        if isinstance(curr, list) and len(curr) > 1:
            max_score = _num(curr[1])
        if max_score is None and isinstance(prev, list) and len(prev) > 1:
            max_score = _num(prev[1])
        layers.append({
            "key": key,
            "label": label,
            "previous": prev_score,
            "current": curr_score,
            "max_score": max_score,
            "delta": _delta(curr_score, prev_score, 2),
        })

    def _conditions(metrics: Dict[str, Any]) -> List[str]:
        raw = metrics.get("acc_conditions")
        return [c for c in raw if isinstance(c, str)] if isinstance(raw, list) else []

    prev_conditions = _conditions(previous_metrics)
    curr_conditions = _conditions(current_metrics)
    prev_score_pct = _num(previous_metrics.get("score_pct"))
    curr_score_pct = _num(current_metrics.get("score_pct"))

    return {
        "previous_id": previous_id,
        "previous_created_at": previous_created_at,
        "previous_signal": previous_signal,
        "current_signal": current_signal,
        "signal_changed": previous_signal != current_signal,
        "previous_score_pct": prev_score_pct,
        "current_score_pct": curr_score_pct,
        "score_delta": _delta(curr_score_pct, prev_score_pct),
        "previous_price": prev_price,
        "current_price": curr_price,
        "price_change_pct": price_change_pct,
        "split_adjusted": factor != 1.0,
        "previous_rsi": _num(previous_metrics.get("rsi")),
        "current_rsi": _num(current_metrics.get("rsi")),
        "layers": layers,
        "new_conditions": [c for c in curr_conditions if c not in prev_conditions],
        "lost_conditions": [c for c in prev_conditions if c not in curr_conditions],
    }


def backfill_history_metrics(db: Session, batch_size: int = 50) -> int:
    """metrics_json が未設定、または古いバージョンの既存履歴を補完する。補完した件数を返す。

    起動時に1回だけ実行される想定。result_json を読み出すため、対象は未補完・旧バージョンの行に限る
    （dump_metrics は先頭が {"v":<版>, になるので、前方一致で現行版かどうかを判定できる）。
    """
    from sqlalchemy import or_

    import db_models  # 循環 import を避けるため関数内で読み込む

    model = db_models.AnalysisHistory
    current_prefix = '{"v":%d,%%' % METRICS_VERSION
    updated = 0
    last_id = None
    while True:
        query = db.query(model).filter(
            or_(model.metrics_json.is_(None), ~model.metrics_json.like(current_prefix))
        )
        if last_id is not None:
            query = query.filter(model.id > last_id)
        rows = query.order_by(model.id).limit(batch_size).all()
        if not rows:
            break
        for row in rows:
            row.metrics_json = dump_metrics(metrics_from_result_json(row.result_json))
            last_id = row.id
        db.commit()
        updated += len(rows)
    if updated:
        logger.info("Backfilled metrics_json for %d analysis histories", updated)
    return updated
