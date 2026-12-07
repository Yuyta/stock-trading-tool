"""後方互換のための分析エンジン ファサードモジュール。"""

from data_fetcher import fetch_fundamentals, fetch_price_history, is_jp_stock
from services.analysis.accumulation import analyze_accumulation as _analyze_accumulation
from services.analysis.engine import analyze
from services.analysis.fundamental import (
    fundamental_unavailable as _fundamental_unavailable,
    fundamental_unavailable_day as _fundamental_unavailable_day,
    score_fundamental as _score_fundamental,
)
from services.analysis.income import score_income as _score_income
from services.analysis.macro import analyze_macro as _analyze_macro
from services.analysis.qualitative import score_qualitative as _score_qualitative
from services.analysis.technical import analyze_technical as _analyze_technical
from services.analysis.utils import is_valid as _is_valid

__all__ = [
    "analyze",
    "fetch_price_history",
    "fetch_fundamentals",
    "is_jp_stock",
    "_analyze_macro",
    "_analyze_technical",
    "_analyze_accumulation",
    "_score_fundamental",
    "_score_income",
    "_score_qualitative",
    "_fundamental_unavailable",
    "_fundamental_unavailable_day",
    "_is_valid",
]
