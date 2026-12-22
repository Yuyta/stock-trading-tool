"""まだ確定していない足（取引時間中の日足など）の判定。

取引時間中の日足は出来高がその時点までの分しかなく、1日分の平均と比べると必ず少なく見える。
分析の時刻によって判定が変わらないよう、指標は確定した足だけで計算する。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

import pandas as pd

from services.performance import exchange_tz

# 日足が確定したとみなす時刻（取引所の現地時間）。大引け後の配信遅延として約30分の余裕を取る
_DAILY_CONFIRMED_AT = {
    "Asia/Tokyo": timedelta(hours=16),
    "America/New_York": timedelta(hours=16, minutes=30),
}
_DEFAULT_CONFIRMED_AT = timedelta(hours=18, minutes=30)

_INTRADAY_MINUTES = {"1m": 1, "2m": 2, "5m": 5, "15m": 15, "30m": 30, "60m": 60, "1h": 60, "90m": 90}
_INTRADAY_FEED_DELAY = timedelta(minutes=20)


def _confirmed_time(bar: pd.Timestamp, timeframe: str) -> pd.Timestamp:
    """その足の値が確定する時刻。"""
    minutes = _INTRADAY_MINUTES.get(timeframe)
    if minutes is not None:
        return bar + timedelta(minutes=minutes) + _INTRADAY_FEED_DELAY
    day = bar.normalize()
    close = _DAILY_CONFIRMED_AT.get(str(bar.tz), _DEFAULT_CONFIRMED_AT)
    if timeframe == "1wk":
        return day - timedelta(days=day.weekday()) + timedelta(days=4) + close  # その週の金曜の大引け後
    if timeframe == "1mo":
        return day + pd.offsets.MonthBegin(1)  # 翌月になれば確定
    return day + close


def split_live_bar(
    price_df: pd.DataFrame, symbol: str, timeframe: str, now: Optional[datetime] = None
) -> Tuple[pd.DataFrame, Optional[float]]:
    """(確定した足だけの DataFrame, 未確定の足があればその現在値) を返す。"""
    if len(price_df) < 2:
        return price_df, None
    last = pd.Timestamp(price_df.index[-1])
    if last.tzinfo is None:
        last = last.tz_localize(exchange_tz(symbol))
    current = pd.Timestamp(now or datetime.now(timezone.utc))
    if current >= _confirmed_time(last, timeframe):
        return price_df, None
    return price_df.iloc[:-1], float(price_df["Close"].iloc[-1])
