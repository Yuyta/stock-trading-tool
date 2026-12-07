from typing import Any, Optional
import pandas as pd


def is_valid(val: Any) -> bool:
    """None, NaN, None-like strings を除外する厳格な判定"""
    if val is None:
        return False
    if isinstance(val, str):
        if val.strip().lower() in {"none", "nan", "null", "n/a", "--", ""}:
            return False
    try:
        if pd.isna(val):
            return False
    except Exception:
        pass
    return True


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def safe_round(val: Any, digits: int = 2) -> Optional[float]:
    if not is_valid(val):
        return None
    try:
        return round(float(val), digits)
    except (TypeError, ValueError):
        return None
