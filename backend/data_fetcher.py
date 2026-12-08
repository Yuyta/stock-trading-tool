import concurrent.futures
import html
import logging
import re
import time
import xml.etree.ElementTree as ET
from threading import Lock
from email.utils import parsedate_to_datetime
from typing import Any, Dict, Optional
from urllib.parse import quote_plus

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from config import MACRO_CACHE_TTL_SECONDS

logger = logging.getLogger(__name__)

_macro_cache_lock = Lock()
_macro_cache_data: Optional[Dict[str, Any]] = None
_macro_cache_expires_at: float = 0.0


def clear_macro_cache() -> None:
    global _macro_cache_data, _macro_cache_expires_at
    with _macro_cache_lock:
        _macro_cache_data = None
        _macro_cache_expires_at = 0.0


# 東証の銘柄コード: 従来の4桁数字に加え、2024年以降の英字入りコード（例: 130A）にも対応
_JP_CODE_RE = re.compile(r"^(\d[0-9A-Z]\d[0-9A-Z])(\.T|\.JP)?$")


def is_jp_stock(symbol: str) -> bool:
    return bool(_JP_CODE_RE.match(symbol.upper()))


def normalize_jp_symbol(symbol: str) -> str:
    m = _JP_CODE_RE.match(symbol.upper())
    if m:
        return m.group(1) + ".T"
    return symbol


def _parse_epoch(value: Any) -> Optional[float]:
    """UNIX秒 / ISO8601 / RFC822 形式の日時を UNIX 秒に変換する。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    try:
        ts = pd.Timestamp(str(value))
    except (ValueError, TypeError):
        try:
            ts = pd.Timestamp(parsedate_to_datetime(str(value)))
        except (ValueError, TypeError, IndexError):
            return None
    if ts.tzinfo is None:
        ts = ts.tz_localize("UTC")
    return ts.timestamp()


def _count_recent(timestamps: list[Optional[float]], within_seconds: float = 86400.0) -> int:
    now_ts = time.time()
    return sum(1 for t in timestamps if t is not None and 0 <= now_ts - t <= within_seconds)


def _to_float(val: Any) -> Optional[float]:
    try:
        if val is None or pd.isna(val):
            return None
        return float(val)
    except (ValueError, TypeError):
        return None


def _normalize_dividend_yield_pct(
    raw_yield: Any, trailing_yield: Any = None
) -> Optional[float]:
    """
    yfinance の dividendYield / fiveYearAvgDividendYield はバージョンや銘柄により
    パーセント表記(例: 2.88)と小数表記(例: 0.0288)が混在し得るため安全に % 単位へ正規化する。
    """
    val = _to_float(raw_yield)
    trailing = _to_float(trailing_yield)
    trailing_pct: Optional[float] = None
    if trailing is not None and trailing >= 0:
        trailing_pct = round(trailing * 100.0, 4) if trailing < 0.35 else round(trailing, 4)

    if val is None or val < 0:
        return trailing_pct

    if trailing_pct is not None and trailing_pct > 0:
        # 100倍すると trailing_pct に近くなる（差が3倍以内）場合は小数表記とみなす
        if abs(val * 100.0 - trailing_pct) < abs(val - trailing_pct) and val < 0.35:
            return round(val * 100.0, 4)
        return round(val, 4)

    # trailing が無い場合：yfinance 1.x の仕様では既にパーセント値（0.03 = 0.03% 等）が基本
    return round(val, 4)


def _normalize_yield_near_reference(raw_yield: Any, reference_pct: Optional[float]) -> Optional[float]:
    """曖昧な小数表記は現在利回りに近い単位を選び、単位誤認を抑える。"""
    val = _to_float(raw_yield)
    if val is None or val < 0:
        return None
    if val < 0.35 and reference_pct is not None and reference_pct >= 0:
        return round(min((val, val * 100.0), key=lambda candidate: abs(candidate - reference_pct)), 4)
    return round(val, 4)


def _extract_cashflow_value(cf: Optional[pd.DataFrame], candidates: list[str]) -> Optional[float]:
    if cf is None or cf.empty:
        return None
    for key in candidates:
        matched = next((idx for idx in cf.index if key.lower() in str(idx).lower()), None)
        if matched is not None:
            series = cf.loc[matched].dropna()
            if not series.empty:
                # 列は新しい日付が先頭に来ることが多いが念のためインデックスで最新取得
                try:
                    series = series.sort_index()
                except Exception:
                    pass
                return _to_float(series.iloc[-1])
    return None


def _analyze_dividend_history(dividends: Optional[pd.Series]) -> tuple[Optional[int], Optional[bool]]:
    """
    配当履歴から「減配なしの継続年数」と「直近の減配有無」を算出する。
    年度途中の未完了年による誤判定を避けるため、過去の支払回数と比較して確定年のみで判定する。
    """
    if dividends is None or dividends.empty:
        return None, None

    try:
        s = dividends.dropna()
        if s.empty:
            return None, None

        yearly = s.groupby(s.index.year).agg(["sum", "count"]).sort_index()
        if len(yearly) < 2:
            return None, None

        years = list(yearly.index)
        # 最新年が前年より明らかに支払回数が少ない場合は途中年として除外
        if len(years) >= 3:
            last_y = years[-1]
            prev_y = years[-2]
            if yearly.loc[last_y, "count"] < yearly.loc[prev_y, "count"]:
                yearly = yearly.iloc[:-1]

        totals = [float(v) for v in yearly["sum"].tolist() if v > 0]
        if len(totals) < 2:
            return None, None

        # 直近の確定年と前年の比較（2%以内の端数・為替誤差は維持とみなす）
        latest = totals[-1]
        prev = totals[-2]
        cut_recent = latest < prev * 0.98

        streak = 0
        for i in range(len(totals) - 1, 0, -1):
            if totals[i] >= totals[i - 1] * 0.98:
                streak += 1
            else:
                break

        return streak, cut_recent
    except Exception as exc:
        logger.debug("Dividend history analysis skipped: %s", type(exc).__name__)
        return None, None


def fetch_price_history(symbol: str, timeframe: str = "1d") -> Optional[pd.DataFrame]:
    try:
        if is_jp_stock(symbol):
            symbol = normalize_jp_symbol(symbol)
        ticker = yf.Ticker(symbol)

        if timeframe in ["1m", "2m", "5m"]:
            period = "5d"
        elif timeframe in ["15m", "30m", "60m", "90m", "1h"]:
            period = "1mo"
        elif timeframe == "1d":
            period = "2y"
        else:
            period = "10y"

        df = ticker.history(period=period, interval=timeframe)
        return df if not df.empty else None
    except Exception as exc:
        logger.error("Failed to fetch price history for %s: %s", symbol, type(exc).__name__)
        return None


def fetch_macro_data() -> Dict[str, Any]:
    global _macro_cache_data, _macro_cache_expires_at
    now = time.monotonic()

    with _macro_cache_lock:
        if _macro_cache_data is not None and now < _macro_cache_expires_at:
            return dict(_macro_cache_data)

    result: Dict[str, Any] = {}
    items = {
        "vix": "^VIX",
        "wti": "CL=F",
        "gold": "GC=F",
        "nikkei": "^N225",
        "us10y": "^TNX",
        "usdjpy": "JPY=X",
        "nasdaq": "^IXIC",
        "spy": "SPY",
        "xlk": "XLK",
        "xlf": "XLF",
        "xle": "XLE",
        "xly": "XLY",
        "jp_bank": "1615.T",
        "jp_trade": "1629.T",
        "jp_auto": "1622.T",
        "jp_semi": "2644.T",
        "topix": "1306.T",
    }

    def fetch_one(key: str, sym: str):
        try:
            df = yf.Ticker(sym).history(period="3mo")
            return key, df["Close"] if not df.empty else None
        except Exception as exc:
            logger.error("Failed to fetch macro data for %s (%s): %s", sym, key, type(exc).__name__)
            return key, None

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        future_to_key = {executor.submit(fetch_one, k, s): k for k, s in items.items()}
        for future in concurrent.futures.as_completed(future_to_key):
            k, data = future.result()
            result[k] = data

    with _macro_cache_lock:
        _macro_cache_data = dict(result)
        _macro_cache_expires_at = time.monotonic() + MACRO_CACHE_TTL_SECONDS

    return result


def _fetch_safe_rss_news(symbol: str) -> tuple[list[str], int]:
    """Returns: (見出しリスト, 直近24時間の記事数)"""
    """URLエンコードとサイズ制限・XML安全パースによりニュース見出しを取得する。"""
    if is_jp_stock(symbol):
        code = quote_plus(symbol.split(".")[0])
        fallback_url = f"https://news.google.com/rss/search?q={code}+stock+news&hl=ja&gl=JP&ceid=JP:ja"
    else:
        encoded_sym = quote_plus(symbol)
        fallback_url = f"https://news.google.com/rss/search?q={encoded_sym}+stock&hl=en-US&gl=US&ceid=US:en"

    try:
        resp = requests.get(fallback_url, timeout=5, allow_redirects=False)
        if not resp.ok:
            return [], 0
        raw_xml = resp.content[:250_000].decode("utf-8", errors="ignore")
        # DOCTYPE / ENTITY 宣言を含む不正XMLを拒否（XXE対策）
        if "<!DOCTYPE" in raw_xml.upper() or "<!ENTITY" in raw_xml.upper():
            return [], 0
        root = ET.fromstring(raw_xml)
        titles: list[str] = []
        published: list[Optional[float]] = []
        for item in root.findall("./channel/item"):
            title = item.findtext("title")
            if title:
                cleaned = html.unescape(title).strip()
                if cleaned:
                    titles.append(cleaned)
                    published.append(_parse_epoch(item.findtext("pubDate")))
            if len(titles) >= 10:
                break
        return titles, _count_recent(published)
    except Exception as exc:
        logger.warning("Fallback news fetch failed for %s: %s", symbol, type(exc).__name__)
        return [], 0


def _fetch_yfinance_fundamentals(symbol: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    try:
        if is_jp_stock(symbol):
            symbol = normalize_jp_symbol(symbol)

        ticker = yf.Ticker(symbol)
        try:
            info = ticker.get_info() or {}
        except Exception as exc:
            logger.warning("Failed to get info for %s: %s", symbol, type(exc).__name__)
            info = {}

        result["name"] = info.get("longName") or info.get("shortName") or symbol

        trailing_pe = _to_float(info.get("trailingPE"))
        forward_pe = _to_float(info.get("forwardPE"))
        result["per"] = forward_pe or trailing_pe
        result["trailing_per"] = trailing_pe
        result["forward_per"] = forward_pe
        result["pbr"] = _to_float(info.get("priceToBook"))

        roe = _to_float(info.get("returnOnEquity"))
        result["roe"] = roe * 100.0 if roe is not None else None

        # 配当関連（単位混在バグを解消）
        trailing_div = info.get("trailingAnnualDividendYield")
        result["dividend_yield"] = _normalize_dividend_yield_pct(info.get("dividendYield"), trailing_div)
        result["five_year_avg_yield"] = _normalize_yield_near_reference(
            info.get("fiveYearAvgDividendYield"), result["dividend_yield"]
        )

        payout = _to_float(info.get("payoutRatio"))
        if payout is not None:
            payout = payout * 100.0 if payout <= 2.0 else payout
        result["payout_ratio"] = payout

        result["average_volume"] = info.get("averageVolume") or info.get("averageVolume10days")

        # 長期将来性・財務健全性メトリクス
        rev_growth = _to_float(info.get("revenueGrowth"))
        result["revenue_growth"] = rev_growth * 100.0 if rev_growth is not None else None

        op_margin = _to_float(info.get("operatingMargins"))
        result["operating_margin"] = op_margin * 100.0 if op_margin is not None else None

        earn_growth = _to_float(info.get("earningsGrowth"))
        result["earnings_growth"] = earn_growth * 100.0 if earn_growth is not None else None

        result["debt_to_equity"] = _to_float(info.get("debtToEquity"))
        result["current_ratio"] = _to_float(info.get("currentRatio"))

        fcf = _to_float(info.get("freeCashflow"))
        ocf = _to_float(info.get("operatingCashflow"))

        # アナリスト目標株価との乖離 (%)
        target_price = _to_float(info.get("targetMeanPrice"))
        cur_price = _to_float(info.get("currentPrice")) or _to_float(info.get("regularMarketPrice"))
        if target_price is not None and cur_price is not None and cur_price > 0:
            result["analyst_upside_pct"] = ((target_price / cur_price) - 1.0) * 100.0

        # キャッシュフロー計算書からの補完と配当支払額取得
        try:
            cf = ticker.cashflow
            if fcf is None:
                fcf = _extract_cashflow_value(cf, ["Free Cash Flow"])
            if ocf is None:
                ocf = _extract_cashflow_value(cf, ["Operating Cash Flow"])
            div_paid = _extract_cashflow_value(cf, ["Cash Dividends Paid", "Common Stock Dividend Paid"])
            if div_paid is not None and abs(div_paid) > 0 and fcf is not None:
                result["fcf_dividend_coverage"] = fcf / abs(div_paid)
        except Exception as exc:
            logger.debug("Cashflow detail fetch skipped for %s: %s", symbol, type(exc).__name__)

        result["free_cash_flow"] = fcf
        result["operating_cash_flow"] = ocf

        # 配当履歴（連続維持/増配・減配有無）
        try:
            streak, cut_recent = _analyze_dividend_history(ticker.dividends)
            result["dividend_streak_years"] = streak
            result["dividend_cut_recent"] = cut_recent
        except Exception as exc:
            logger.debug("Dividend history fetch skipped for %s: %s", symbol, type(exc).__name__)

        # 営業利益成長率（直近最大3期平均）
        try:
            fin = ticker.financials
            if fin is not None and not fin.empty:
                op_key = next(
                    (k for k in fin.index if "Operating" in str(k) and "Income" in str(k)),
                    None,
                )
                if op_key:
                    vals = list(fin.loc[op_key].sort_index().dropna())
                    growths = []
                    for i in range(1, len(vals)):
                        prev = vals[i - 1]
                        if prev != 0:
                            growth = (vals[i] - prev) / abs(prev) * 100.0
                            growth = max(-500.0, min(500.0, growth))
                            growths.append(growth)
                    if growths:
                        result["op_income_growth_avg"] = float(np.mean(growths[-3:]))
        except Exception as exc:
            logger.error("Error calculating fundamental growth for %s: %s", symbol, type(exc).__name__)

        result["market_cap"] = info.get("marketCap")
        result["sector"] = info.get("sector")
        result["industry"] = info.get("industry")

        # ニュース取得
        news_headlines = []
        try:
            news = ticker.news
            if news:
                news_headlines = [
                    (n.get("content", {}).get("title", "") or n.get("title", ""))
                    for n in news[:10]
                ]
                news_headlines = [h for h in news_headlines if h]
                # yfinance の新形式は content.pubDate (ISO8601)、旧形式は providerPublishTime (UNIX秒)
                result["news_count_24h"] = _count_recent([
                    _parse_epoch((n.get("content") or {}).get("pubDate") or n.get("providerPublishTime"))
                    for n in news
                ])
        except Exception as exc:
            logger.error("Error fetching news for %s: %s", symbol, type(exc).__name__)

        if not news_headlines:
            rss_titles, rss_recent_count = _fetch_safe_rss_news(symbol)
            news_headlines = rss_titles
            result["news_count_24h"] = rss_recent_count

        result["news_headlines"] = news_headlines

        # 決算日
        try:
            cal = ticker.get_calendar()
            if cal is not None and "Earnings Date" in cal:
                e_dates = cal["Earnings Date"]
                if isinstance(e_dates, list) and len(e_dates) > 0:
                    result["next_earnings_date"] = (
                        e_dates[0].strftime("%Y-%m-%d") if hasattr(e_dates[0], "strftime") else str(e_dates[0])
                    )
                elif hasattr(e_dates, "iloc") and not e_dates.empty:
                    result["next_earnings_date"] = (
                        e_dates.iloc[0].strftime("%Y-%m-%d")
                        if hasattr(e_dates.iloc[0], "strftime")
                        else str(e_dates.iloc[0])
                    )
        except Exception as exc:
            logger.debug("Earnings date not available for %s: %s", symbol, type(exc).__name__)

    except Exception as exc:
        logger.error("Final error in _fetch_yfinance_fundamentals for %s: %s", symbol, type(exc).__name__)
    return result


def _fetch_jquants(symbol: str, refresh_token: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    try:
        resp = requests.post(
            "https://api.jquants.com/v1/token/auth_refresh",
            params={"refreshtoken": refresh_token},
            timeout=10,
        )
        if resp.status_code != 200:
            return result
        id_token = resp.json().get("idToken")
        if not id_token:
            return result

        headers = {"Authorization": f"Bearer {id_token}"}
        code = symbol.split(".")[0]

        stmts_resp = requests.get(
            "https://api.jquants.com/v1/fins/statements",
            params={"code": code},
            headers=headers,
            timeout=15,
        )
        if stmts_resp.status_code == 200:
            stmts = stmts_resp.json().get("statements", [])
            if stmts:
                stmts = sorted(
                    stmts,
                    key=lambda x: x.get("DisclosedDate") or x.get("DisclosuresSince", ""),
                    reverse=False,
                )
                latest = stmts[-1]

                result["per"] = _to_float(latest.get("PriceEarningsRatio") or latest.get("PER"))
                result["pbr"] = _to_float(latest.get("PriceBookValueRatio") or latest.get("PBR"))

                roe = _to_float(latest.get("ROE") or latest.get("ReturnOnEquity"))
                if roe is None:
                    net_income = _to_float(latest.get("NetIncome") or latest.get("Profit"))
                    equity = _to_float(latest.get("Equity") or latest.get("NetAssets"))
                    if net_income is not None and equity and equity != 0:
                        roe = (net_income / equity) * 100.0
                result["roe"] = roe

                # 四半期と通期(FY)混在による成長率誤計算を防ぐため、FYレコードを抽出
                fy_stmts = [
                    s for s in stmts
                    if "FY" in str(s.get("TypeOfDocument", "")).upper()
                    or str(s.get("TypeOfCurrentPeriod", "")).upper() == "FY"
                ]
                # FY実績が2期以上そろわない場合、四半期をFYと混ぜて成長率を作らない。
                target_stmts = fy_stmts if len(fy_stmts) >= 2 else []

                op_key = next(
                    (k for k in ["OperatingProfit", "OperatingIncome"] if k in target_stmts[-1]),
                    None,
                ) if len(target_stmts) >= 2 else None
                if op_key and len(target_stmts) >= 2:
                    op_vals = [v for v in (_to_float(s.get(op_key)) for s in target_stmts) if v is not None]
                    if len(op_vals) >= 2:
                        growths = []
                        for i in range(1, len(op_vals)):
                            if op_vals[i - 1] != 0:
                                g = (op_vals[i] - op_vals[i - 1]) / abs(op_vals[i - 1]) * 100.0
                                g = max(-500.0, min(500.0, g))
                                growths.append(g)
                        if growths:
                            result["op_income_growth_avg"] = float(np.mean(growths[-3:]))
    except Exception as exc:
        logger.error("Error in _fetch_jquants for %s: %s", symbol, type(exc).__name__)

    return result


def fetch_fundamentals(symbol: str, jquants_refresh_token: Optional[str] = None) -> Dict[str, Any]:
    yf_data = _fetch_yfinance_fundamentals(symbol)

    if is_jp_stock(symbol) and jquants_refresh_token:
        jq_data = _fetch_jquants(symbol, jquants_refresh_token)

        for key in ["per", "pbr", "roe", "op_income_growth_avg"]:
            if jq_data.get(key) is not None:
                yf_data[key] = jq_data[key]

        if any(jq_data.get(k) is not None for k in ["per", "pbr", "roe", "op_income_growth_avg"]):
            yf_data["_jq_success"] = True

    return yf_data
