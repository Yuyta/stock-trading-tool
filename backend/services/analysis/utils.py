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


def wilder_rsi(closes: pd.Series, period: int = 14) -> pd.Series:
    """Wilder の平滑化（標準的な RSI 定義）による RSI 系列を返す。"""
    delta = closes.diff()
    gain = delta.clip(lower=0).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    loss = (-delta).clip(lower=0).ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = gain / (loss + 1e-9)
    return 100.0 - 100.0 / (1.0 + rs)


# マクロのセクター指標ラベル → yfinance の sector / industry に含まれるキーワード
_SECTOR_KEYWORDS: dict[str, tuple[str, ...]] = {
    "XLK": ("technology",),
    "XLF": ("financial",),
    "XLE": ("energy",),
    "XLY": ("consumer cyclical",),
    "銀行": ("banks",),
    "商社": ("conglomerates", "industrial distribution"),
    "自動車": ("auto manufacturers", "auto parts"),
    "半導体": ("semiconductor",),
}
JP_SECTOR_LABELS = frozenset({"銀行", "商社", "自動車", "半導体"})


def sector_matches(labels: list[str], sector: Any, industry: Any = None, jp_stock: Optional[bool] = None) -> bool:
    """
    マクロ側のセクターラベル（ETF名や日本語業種名）が銘柄の sector / industry と一致するか判定する。
    jp_stock を指定した場合、日本株には日本の業種ラベル、それ以外には米国セクターETFのみを照合する。
    """
    text = " ".join(str(v).lower() for v in (sector, industry) if is_valid(v))
    if not text:
        return False
    for label in labels:
        if jp_stock is not None and (label in JP_SECTOR_LABELS) != jp_stock:
            continue
        keywords = _SECTOR_KEYWORDS.get(label, (label.lower(),))
        if any(kw in text for kw in keywords):
            return True
    return False


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def safe_round(val: Any, digits: int = 2) -> Optional[float]:
    if not is_valid(val):
        return None
    try:
        return round(float(val), digits)
    except (TypeError, ValueError):
        return None
