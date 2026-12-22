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


_JQUANTS_SUMMARY_URL = "https://api.jquants.com/v2/fins/summary"
_JQUANTS_MAX_PAGES = 3
# 通期決算がこの日数より古い場合は、yfinance の直近の値を優先する（無料プランは12週間遅れ）
_JQUANTS_MAX_REPORT_AGE_DAYS = 460


def _latest_annual_reports(records: list[Dict[str, Any]]) -> list[Dict[str, Any]]:
    """通期決算短信だけを事業年度ごとに1件（訂正があれば最後の開示）にまとめ、古い順で返す。

    業績予想の修正や四半期決算は、実績の通期値を持たないため対象にしない。
    """
    by_year: Dict[str, Dict[str, Any]] = {}
    ordered = sorted(records, key=lambda r: (str(r.get("DiscDate") or ""), str(r.get("DiscTime") or "")))
    for record in ordered:
        if not str(record.get("DocType") or "").startswith("FYFinancialStatements"):
            continue
        fy_end = str(record.get("CurFYEn") or "")
        if fy_end:
            by_year[fy_end] = record
    return [by_year[key] for key in sorted(by_year)]


def _annual_growth_pct(reports: list[Dict[str, Any]], key: str) -> list[float]:
    """連続する事業年度どうしの前年比（%）。決算期変更で期間が1年でない年度は比較しない。"""
    def period(record: Dict[str, Any]) -> Optional[tuple[pd.Timestamp, pd.Timestamp]]:
        start = pd.to_datetime(record.get("CurFYSt"), errors="coerce")
        end = pd.to_datetime(record.get("CurFYEn"), errors="coerce")
        if pd.isna(start) or pd.isna(end) or not 350 <= (end - start).days <= 380:
            return None
        return start, end

    growths: list[float] = []
    for prev, curr in zip(reports, reports[1:]):
        prev_period, curr_period = period(prev), period(curr)
        if not prev_period or not curr_period or not 0 <= (curr_period[0] - prev_period[1]).days <= 5:
            continue
        before, after = _to_float(prev.get(key)), _to_float(curr.get(key))
        if before is None or after is None or before == 0:
            continue
        growths.append(max(-500.0, min(500.0, (after - before) / abs(before) * 100.0)))
    return growths


def _fetch_jquants(symbol: str, api_key: str) -> Dict[str, Any]:
    """J-Quants API V2 の決算短信サマリーから、通期実績に基づく営業利益成長率と ROE を求める。

    無料プランのデータは12週間遅れのため、日々変わる PER / PBR はここでは扱わず yfinance の値を使う。
    戻り値の `_jq_status` は "ok" / "no_data" / "invalid_key" / "rate_limited" / "error"。
    """
    if not api_key.isascii():
        return {"_jq_status": "invalid_key"}

    records: list[Dict[str, Any]] = []
    params = {"code": symbol.split(".")[0]}
    try:
        for _ in range(_JQUANTS_MAX_PAGES):
            resp = requests.get(_JQUANTS_SUMMARY_URL, params=params, headers={"x-api-key": api_key}, timeout=15,
                                allow_redirects=False)
            if resp.status_code in (401, 403):
                return {"_jq_status": "invalid_key"}
            if resp.status_code == 429:
                return {"_jq_status": "rate_limited"}
            if resp.status_code != 200:
                logger.warning("J-Quants returned HTTP %s for %s", resp.status_code, symbol)
                return {"_jq_status": "error"}
            body = resp.json()
            records.extend(r for r in body.get("data") or [] if isinstance(r, dict))
            next_page = body.get("pagination_key")
            if not next_page:
                break
            params = {**params, "pagination_key": next_page}
    except Exception as exc:
        logger.error("Error in _fetch_jquants for %s: %s", symbol, type(exc).__name__)
        return {"_jq_status": "error"}

    result: Dict[str, Any] = {}
    reports = _latest_annual_reports(records)
    if reports:
        latest = reports[-1]
        eps, bps = _to_float(latest.get("EPS")), _to_float(latest.get("BPS"))
        if eps is not None and bps is not None and bps > 0:
            result["roe"] = eps / bps * 100.0
        else:
            profit, equity = _to_float(latest.get("NP")), _to_float(latest.get("Eq"))
            if profit is not None and equity is not None and equity > 0:
                result["roe"] = profit / equity * 100.0
        growths = _annual_growth_pct(reports, "OP")
        if growths:
            result["op_income_growth_avg"] = float(np.mean(growths[-3:]))
            result["_jq_growth_years"] = len(growths[-3:])
        if result:
            result["_jq_fy_end"] = str(latest.get("CurFYEn"))
    result["_jq_status"] = "ok" if result else "no_data"
    return result


def _merge_jquants(yf_data: Dict[str, Any], jq_data: Dict[str, Any]) -> Dict[str, Any]:
    """J-Quants の値で yfinance の値を上書きする。古い決算や1年分だけの成長率では上書きせず、欠損の補完にだけ使う。

    `_jq_used` は、J-Quants の値を1つでも採用したかどうか。
    """
    merged = {**yf_data, "_jq_status": jq_data.get("_jq_status"), "_jq_fy_end": jq_data.get("_jq_fy_end")}
    fy_end = pd.to_datetime(jq_data.get("_jq_fy_end"), errors="coerce")
    is_fresh = not pd.isna(fy_end) and (pd.Timestamp.now() - fy_end).days <= _JQUANTS_MAX_REPORT_AGE_DAYS
    prefer = {"roe": is_fresh, "op_income_growth_avg": is_fresh and jq_data.get("_jq_growth_years", 0) >= 2}
    used = False
    for key, preferred in prefer.items():
        if jq_data.get(key) is not None and (preferred or merged.get(key) is None):
            merged[key] = jq_data[key]
            used = True
    merged["_jq_used"] = used
    return merged


def fetch_fundamentals(symbol: str, jquants_api_key: Optional[str] = None) -> Dict[str, Any]:
    yf_data = _fetch_yfinance_fundamentals(symbol)

    if is_jp_stock(symbol) and jquants_api_key:
        return _merge_jquants(yf_data, _fetch_jquants(symbol, jquants_api_key))
    return yf_data
