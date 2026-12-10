"""ユーザー設定の読み書きとマイスコアの計算。"""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from pydantic import ValidationError
from sqlalchemy.orm import Session

import db_models
from models import UserPreferences

logger = logging.getLogger(__name__)


def load_preferences(db: Session, user_id: uuid.UUID) -> UserPreferences:
    row = db.get(db_models.UserPreference, user_id)
    if row is None:
        return UserPreferences()
    try:
        return UserPreferences.model_validate(json.loads(row.prefs_json))
    except (ValueError, ValidationError):
        logger.warning("Invalid stored preferences for user; falling back to defaults")
        return UserPreferences()


def save_preferences(db: Session, user_id: uuid.UUID, prefs: UserPreferences) -> UserPreferences:
    row = db.get(db_models.UserPreference, user_id)
    payload = prefs.model_dump_json()
    if row is None:
        db.add(db_models.UserPreference(user_id=user_id, prefs_json=payload))
    else:
        row.prefs_json = payload
    db.commit()
    return prefs


def my_score(layers: Any, weights: Dict[str, float]) -> Optional[float]:
    """metrics の layers（{key: [score, max]}）からマイスコア（0〜100）を計算する。

    重み付きの得点合計 ÷ 重み付きの満点合計。データのないレイヤーは分母からも除く。
    """
    if not isinstance(layers, dict):
        return None
    earned = possible = 0.0
    for key, weight in weights.items():
        entry = layers.get(key)
        if not weight or not isinstance(entry, list) or len(entry) < 2:
            continue
        score, max_score = entry[0], entry[1]
        if not isinstance(score, (int, float)) or not isinstance(max_score, (int, float)) or max_score <= 0:
            continue
        earned += weight * max(0.0, min(float(score), float(max_score)))
        possible += weight * float(max_score)
    if possible <= 0:
        return None
    return round(earned / possible * 100.0, 1)


@dataclass
class MyScoreFilter:
    threshold: float
    predicate: Callable[[Dict[str, Any]], bool]


def my_score_filter(db: Session, user_id: uuid.UUID) -> Optional[MyScoreFilter]:
    """マイスコアが有効なら、答え合わせ用の「マイスコア ≥ 閾値」判定を返す。"""
    prefs = load_preferences(db, user_id)
    if not prefs.my_score_enabled:
        return None
    weights = prefs.layer_weights.model_dump()

    def predicate(row: Dict[str, Any]) -> bool:
        score = my_score((row.get("metrics") or {}).get("layers"), weights)
        return score is not None and score >= prefs.buy_threshold

    return MyScoreFilter(threshold=prefs.buy_threshold, predicate=predicate)
