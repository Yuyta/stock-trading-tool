"""株式分割・併合をまたぐ価格と株数の換算。

Yahoo の過去の株価は「今の株数」基準に遡って調整される。一方、分析時に保存した株価や
ユーザーが登録した取得単価は「その時点の株数」基準のままなので、比べる前に基準をそろえる。
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any, Iterable, List, Optional, Tuple

import pandas as pd

# (権利落ち日, 比率)。1株を5株にする分割は 5.0、10株を1株にする併合は 0.1
Split = Tuple[date, float]

_MAX_RATIO = 1000.0
MAX_SPLITS = 10


def clean_splits(items: Iterable[Any]) -> List[Split]:
    """(日付, 比率) の並びから、不正な値と 1:1 を除いて日付順に返す。日付は date か ISO 文字列。"""
    result: dict[date, float] = {}
    for item in items:
        try:
            day, ratio = item
            day = date.fromisoformat(day) if isinstance(day, str) else day
            ratio = float(ratio)
        except (TypeError, ValueError):
            continue
        if not isinstance(day, date) or not math.isfinite(ratio) or ratio == 1.0:
            continue
        if 1.0 / _MAX_RATIO <= ratio <= _MAX_RATIO:
            result[day] = ratio
    return sorted(result.items())[-MAX_SPLITS:]


def splits_from_series(series: Optional[pd.Series]) -> List[Split]:
    """yfinance の "Stock Splits" 列（分割のない日は 0）から分割だけを取り出す。"""
    if series is None or series.empty:
        return []
    return clean_splits((ts.date(), ratio) for ts, ratio in zip(pd.DatetimeIndex(series.index), series))


def split_factor(splits: Iterable[Split], after: date) -> float:
    """after より後に行われた分割の累積比率。過去の株価はこの値で割り、株数は掛けると今の基準になる。"""
    factor = 1.0
    for day, ratio in splits:
        if day > after:
            factor *= ratio
    return factor


def adjust_price(price: float, factor: float, reference: Optional[float] = None) -> float:
    """保存済みの株価を今の株数基準に直す。

    分割の前後では、Yahoo が分割の情報より先に株価だけを調整していることがある。同じ日の終値 reference と
    比べて、換算した値が大きくずれ、換算前の方が近い場合は、すでに調整済みとみなして換算しない。
    """
    adjusted = price / factor
    if factor != 1.0 and reference is not None and reference > 0 and price > 0:
        gap, raw_gap = abs(math.log(adjusted / reference)), abs(math.log(price / reference))
        if gap > 0.3 and raw_gap < gap:
            return price
    return adjusted
