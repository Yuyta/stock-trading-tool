from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Optional
import pandas as pd

from models import RiskInfo
from services.analysis.volatility import annual_volatility, expected_ranges, stop_width
from services.performance import HORIZONS

# 値動きから損切り幅を求められないとき（日足以外・上場直後など）の固定幅
_FIXED_STOPS = {"swing": 0.07, "long_hold_warning": 0.10, "long_hold_exit": 0.15}


def _earnings_warning(fund_data: Optional[Dict[str, Any]], horizon_days: int) -> Optional[str]:
    """予想レンジの期間内に決算発表の予定があれば、注意書きを返す。"""
    try:
        earnings = date.fromisoformat(str((fund_data or {}).get("next_earnings_date")))
    except ValueError:
        return None
    today = datetime.now(timezone.utc).date()
    if today <= earnings <= today + timedelta(days=round(horizon_days * 7 / 5)):
        return f"⚠️ 期間内に決算発表の予定があります（{earnings.isoformat()}）。予想レンジを超える値動きに注意してください。"
    return None


def build_risk_info(
    price_df: pd.DataFrame,
    fund_data: Optional[Dict[str, Any]],
    trade_style: str,
    jp_stock: bool,
    liquidity_ok: Optional[bool],
    avg_vol: Optional[float],
    ratio: float,
    timeframe: str = "1d",
    live_price: Optional[float] = None,
) -> RiskInfo:
    """price_df は確定した足だけ。live_price（取引時間中の現在値）があれば、各ラインの起点に使う。"""
    current_price = live_price if live_price is not None else float(price_df["Close"].iloc[-1])
    high_60d = max(float(price_df["Close"].tail(60).max()), current_price)
    warnings_list: list[str] = []

    market_cap = fund_data.get("market_cap") if fund_data else None
    if market_cap:
        if jp_stock and market_cap < 10_000_000_000:
            warnings_list.append("⚠️ 時価総額100億円未満の小型株のため、値動きリスクが高めです。")
        elif not jp_stock and market_cap < 100_000_000:
            warnings_list.append("⚠️ 小型株のため、ボラティリティリスクが高めです。")

    safe_avg_vol = float(avg_vol) if avg_vol is not None and not pd.isna(avg_vol) else None

    if trade_style == "day":
        return RiskInfo(
            liquidity_ok=liquidity_ok,
            avg_daily_volume=safe_avg_vol,
            trailing_stop_base=round(current_price * 0.98, 2),
            trailing_stop_base_label="損切り目安 (−2%)",
            trailing_stop_high=round(high_60d * 0.97, 2),
            trailing_stop_high_label="高値から −3%",
            warnings=warnings_list,
        )

    # 変動率に基づく見積もりは日足で検証したものなので、日足のときだけ使う
    volatility = annual_volatility(price_df["Close"]) if timeframe == "1d" else None
    horizons = HORIZONS["long_hold" if trade_style == "long_hold" else "swing"]
    ranges = expected_ranges(current_price, volatility, horizons) if volatility is not None else []
    if ranges:
        earnings_note = _earnings_warning(fund_data, horizons[-1])
        if earnings_note:
            warnings_list.append(earnings_note)

    def width(kind: str) -> float:
        return stop_width(kind, volatility) if volatility is not None else _FIXED_STOPS[kind]

    common: Dict[str, Any] = {
        "liquidity_ok": liquidity_ok,
        "avg_daily_volume": safe_avg_vol,
        "annual_volatility_pct": round(volatility * 100.0, 1) if volatility is not None else None,
        "expected_ranges": ranges,
        "stop_is_volatility_based": volatility is not None,
        "warnings": warnings_list,
    }

    if trade_style == "long_hold":
        warn, leave = width("long_hold_warning"), width("long_hold_exit")
        dist_from_high = (current_price / high_60d - 1.0) * 100.0 if high_60d > 0 else 0.0
        if dist_from_high < -15.0:
            warnings_list.append(
                f"❌ 直近高値から {dist_from_high:.1f}% 下落しています。業績や配当方針に変化がないか確認してください。"
            )
        elif dist_from_high < -10.0:
            warnings_list.append(f"⚠️ 直近高値から {dist_from_high:.1f}% 下落（警戒ライン）。")

        if ratio >= 0.65 and dist_from_high < -12.0:
            warnings_list.append("✅ 総合評価が高い中での調整局面です。長期目線での分割買い増し候補です。")

        return RiskInfo(
            **common,
            trailing_stop_base=round(current_price * (1.0 - warn), 2),
            trailing_stop_base_label=f"警戒ライン (−{_pct(warn)}%)",
            trailing_stop_high=round(current_price * (1.0 - leave), 2),
            trailing_stop_high_label=f"撤退検討 (−{_pct(leave)}%)",
        )

    stop = width("swing")
    from_high = stop * 10.0 / 7.0  # 高値からのラインは、従来の −7% : −10% の比率を保つ
    return RiskInfo(
        **common,
        trailing_stop_base=round(current_price * (1.0 - stop), 2),
        trailing_stop_base_label=f"損切り目安 (−{_pct(stop)}%)",
        trailing_stop_high=round(high_60d * (1.0 - from_high), 2),
        trailing_stop_high_label=f"高値から −{_pct(from_high)}%",
    )


def _pct(width: float) -> str:
    return f"{width * 100.0:.1f}".removesuffix(".0")
