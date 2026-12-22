"""答え合わせ・保有銘柄評価用の日足終値と株式分割の取得、メモリキャッシュ。

Render 無料枠はスリープでメモリが消えるため、キャッシュは「あれば使う」程度の位置づけ。
Yahoo 側のレート制限を避けるため、未キャッシュの銘柄はまとめて1回の yf.download で取得する。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from threading import Lock
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd

from services.splits import Split, splits_from_series

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 6 * 60 * 60
_MAX_CACHE_SYMBOLS = 300


@dataclass(frozen=True)
class DailyPrices:
    """終値（index は date。過去分も今の株数基準に調整済み）と、取得期間内の株式分割。"""

    closes: pd.Series
    splits: List[Split] = field(default_factory=list)


# symbol -> (取得時刻, 取得開始日, 終値と分割)
_cache: Dict[str, Tuple[float, date, DailyPrices]] = {}
_lock = Lock()


def clear_price_cache() -> None:
    with _lock:
        _cache.clear()


def _to_date_index(series: pd.Series) -> pd.Series:
    series = series.dropna()
    if series.empty:
        return series
    index = pd.DatetimeIndex(series.index)
    if index.tz is not None:
        index = index.tz_localize(None)
    result = pd.Series(series.to_numpy(dtype=float), index=[ts.date() for ts in index])
    return result[~result.index.duplicated(keep="last")].sort_index()


def _download(symbols: List[str], start: date) -> Dict[str, DailyPrices]:
    """yfinance から日足終値と株式分割を取得する。取得できなかった銘柄は結果に含めない。"""
    import yfinance as yf

    if not symbols:
        return {}
    try:
        df = yf.download(
            symbols,
            start=start.isoformat(),
            interval="1d",
            auto_adjust=False,
            actions=True,
            progress=False,
            group_by="ticker",
            threads=False,
        )
    except Exception as exc:  # ネットワーク・Yahoo 側エラー
        logger.warning("Batch price download failed: %s", type(exc).__name__)
        return {}
    if df is None or df.empty:
        return {}

    result: Dict[str, DailyPrices] = {}
    for symbol in symbols:
        try:
            if isinstance(df.columns, pd.MultiIndex):
                if symbol not in df.columns.get_level_values(0):
                    continue
                table = df[symbol]
            else:
                table = df
            series = _to_date_index(table["Close"])
            splits = splits_from_series(table["Stock Splits"].dropna()) if "Stock Splits" in table.columns else []
        except Exception:
            continue
        if not series.empty:
            result[symbol] = DailyPrices(series, splits)
    return result


def get_daily_prices(symbols: Iterable[str], start: date) -> Dict[str, DailyPrices]:
    """銘柄ごとの日足終値と株式分割（start の少し前から）を返す。取得できない銘柄は含めない。"""
    wanted = sorted({s for s in symbols if s})
    fetch_start = start - timedelta(days=10)
    now = time.monotonic()

    found: Dict[str, DailyPrices] = {}
    missing: List[str] = []
    with _lock:
        for symbol in wanted:
            cached = _cache.get(symbol)
            if cached and now - cached[0] < CACHE_TTL_SECONDS and cached[1] <= fetch_start:
                found[symbol] = cached[2]
            else:
                missing.append(symbol)

    if missing:
        fetched = _download(missing, fetch_start)
        with _lock:
            for symbol, prices in fetched.items():
                _cache[symbol] = (time.monotonic(), fetch_start, prices)
                found[symbol] = prices
            if len(_cache) > _MAX_CACHE_SYMBOLS:
                for key, _ in sorted(_cache.items(), key=lambda kv: kv[1][0])[: len(_cache) - _MAX_CACHE_SYMBOLS]:
                    _cache.pop(key, None)
    return found


def latest_close(prices: Optional[DailyPrices]) -> Optional[Tuple[date, float]]:
    if prices is None or prices.closes.empty:
        return None
    series = prices.closes
    return series.index[-1], float(series.iloc[-1])
