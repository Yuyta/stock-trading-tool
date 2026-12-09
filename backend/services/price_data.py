"""答え合わせ・保有銘柄評価用の日足終値の取得とメモリキャッシュ。

Render 無料枠はスリープでメモリが消えるため、キャッシュは「あれば使う」程度の位置づけ。
Yahoo 側のレート制限を避けるため、未キャッシュの銘柄はまとめて1回の yf.download で取得する。
"""

from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from threading import Lock
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 6 * 60 * 60
_MAX_CACHE_SYMBOLS = 300

# symbol -> (取得時刻, 取得開始日, 終値シリーズ[index は date])
_cache: Dict[str, Tuple[float, date, pd.Series]] = {}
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


def _download(symbols: List[str], start: date) -> Dict[str, pd.Series]:
    """yfinance から日足終値を取得する。取得できなかった銘柄は結果に含めない。"""
    import yfinance as yf

    if not symbols:
        return {}
    try:
        df = yf.download(
            symbols,
            start=start.isoformat(),
            interval="1d",
            auto_adjust=False,
            progress=False,
            group_by="ticker",
            threads=False,
        )
    except Exception as exc:  # ネットワーク・Yahoo 側エラー
        logger.warning("Batch price download failed: %s", type(exc).__name__)
        return {}
    if df is None or df.empty:
        return {}

    result: Dict[str, pd.Series] = {}
    for symbol in symbols:
        try:
            if isinstance(df.columns, pd.MultiIndex):
                if symbol not in df.columns.get_level_values(0):
                    continue
                close = df[symbol]["Close"]
            else:
                close = df["Close"]
            series = _to_date_index(close)
        except Exception:
            continue
        if not series.empty:
            result[symbol] = series
    return result


def get_daily_closes(symbols: Iterable[str], start: date) -> Dict[str, pd.Series]:
    """銘柄ごとの日足終値（start の少し前から）を返す。取得できない銘柄は含めない。"""
    wanted = sorted({s for s in symbols if s})
    fetch_start = start - timedelta(days=10)
    now = time.monotonic()

    found: Dict[str, pd.Series] = {}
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
            for symbol, series in fetched.items():
                _cache[symbol] = (time.monotonic(), fetch_start, series)
                found[symbol] = series
            if len(_cache) > _MAX_CACHE_SYMBOLS:
                for key, _ in sorted(_cache.items(), key=lambda kv: kv[1][0])[: len(_cache) - _MAX_CACHE_SYMBOLS]:
                    _cache.pop(key, None)
    return found


def latest_close(series: Optional[pd.Series]) -> Optional[Tuple[date, float]]:
    if series is None or series.empty:
        return None
    return series.index[-1], float(series.iloc[-1])
