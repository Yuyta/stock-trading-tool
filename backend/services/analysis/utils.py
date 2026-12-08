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


# 為替感応度の業種分類（yfinance の sector / industry に含まれるキーワードで判定）
# 輸出・海外売上比率が高い業種: 円安で円換算の売上・利益が増える
_FX_EXPORTER_KEYWORDS = (
    "auto manufacturers", "auto parts", "semiconductor", "electronic components",
    "consumer electronics", "scientific & technical instruments", "specialty industrial machinery",
    "farm & heavy construction machinery", "electrical equipment", "computer hardware",
    "electronic gaming", "specialty chemicals",
)
# 輸入コスト比率が高い / 内需中心の業種: 円安で原材料・燃料などの輸入コストが増える
_FX_IMPORTER_KEYWORDS = (
    "utilities", "consumer defensive", "airlines", "oil & gas refining", "paper & paper products",
    "apparel retail", "home improvement retail", "department stores", "restaurants", "furnishings",
)


def classify_fx_sensitivity(sector: Any, industry: Any) -> str:
    """日本株の為替感応度を "exporter"（円安メリット）/ "importer"（円高メリット）/ "neutral" で返す。"""
    text = " ".join(str(v).lower() for v in (sector, industry) if is_valid(v))
    if not text:
        return "neutral"
    # 業界(industry)の方が具体的なため、輸出キーワードを優先して判定する
    if any(kw in text for kw in _FX_EXPORTER_KEYWORDS):
        return "exporter"
    if any(kw in text for kw in _FX_IMPORTER_KEYWORDS):
        return "importer"
    return "neutral"


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def safe_round(val: Any, digits: int = 2) -> Optional[float]:
    if not is_valid(val):
        return None
    try:
        return round(float(val), digits)
    except (TypeError, ValueError):
        return None
