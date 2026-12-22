"""直近の変動率から、今後の値動きの幅（予想レンジ・損切り幅）を見積もる。

株価の「方向」は当てにくいが「動く幅」は直近の変動率からかなり安定して見積もれる。
係数は日米の流動性上位140銘柄（2017年〜）の毎週末のデータから、2022年9月までの値で決めた。
幅 = 係数 × 年率変動率 ^ 指数。単純な √時間 則だと、静かな銘柄で狭すぎ、激しい銘柄で広すぎるため、
指数を1より小さくして平均への回帰を反映している。検証結果は docs/analysis_logic.md を参照。
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import pandas as pd

from models import ExpectedRange

LOOKBACK_DAYS = 60
RANGE_CONFIDENCE_PCT = 80

# 営業日数 -> (係数, 指数)。対数リターンの絶対値が80%の確率で収まる幅
_RANGE_COEFFICIENTS: Dict[int, Tuple[float, float]] = {
    5: (0.1212, 0.709),
    20: (0.2125, 0.590),
    60: (0.3184, 0.488),
}

# 従来の固定幅（スイング −7%、長期 −10% / −15%）と平均的な触れやすさを変えずに、銘柄ごとの差をならした幅
_STOP_COEFFICIENTS: Dict[str, Tuple[float, float]] = {
    "swing": (0.1540, 0.604),
    "long_hold_warning": (0.1781, 0.442),
    "long_hold_exit": (0.2446, 0.384),
}

_MIN_VOLATILITY, _MAX_VOLATILITY = 0.08, 1.5


def annual_volatility(closes: pd.Series) -> Optional[float]:
    """直近60営業日の日次リターンから求めた年率変動率（0.25 = 25%）。日足以外には使わない。"""
    returns = closes.pct_change().dropna().tail(LOOKBACK_DAYS)
    if len(returns) < LOOKBACK_DAYS:
        return None
    value = float(returns.std()) * math.sqrt(252)
    return value if math.isfinite(value) and value > 0 else None


def _width(coefficients: Tuple[float, float], volatility: float) -> float:
    scale, exponent = coefficients
    return scale * min(max(volatility, _MIN_VOLATILITY), _MAX_VOLATILITY) ** exponent


def expected_ranges(price: float, volatility: float, horizons: List[int]) -> List[ExpectedRange]:
    """各営業日数後の株価が約80%の確率で収まる範囲。上がるか下がるかは予想しない。"""
    ranges = []
    for days in horizons:
        coefficients = _RANGE_COEFFICIENTS.get(days)
        if coefficients is None:
            continue
        width = _width(coefficients, volatility)
        low, high = math.exp(-width), math.exp(width)
        ranges.append(ExpectedRange(
            horizon_days=days,
            low=round(price * low, 2),
            high=round(price * high, 2),
            low_pct=round((low - 1.0) * 100.0, 1),
            high_pct=round((high - 1.0) * 100.0, 1),
            confidence_pct=RANGE_CONFIDENCE_PCT,
        ))
    return ranges


def stop_width(kind: str, volatility: float) -> float:
    """損切り・警戒ラインまでの下落率（0.07 = −7%）。"""
    return _width(_STOP_COEFFICIENTS[kind], volatility)
