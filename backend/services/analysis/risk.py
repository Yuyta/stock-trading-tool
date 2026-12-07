from typing import Any, Dict, Optional
import pandas as pd

from models import RiskInfo


def build_risk_info(
    price_df: pd.DataFrame,
    fund_data: Optional[Dict[str, Any]],
    trade_style: str,
    jp_stock: bool,
    liquidity_ok: Optional[bool],
    avg_vol: Optional[float],
    ratio: float,
) -> RiskInfo:
    current_price = float(price_df["Close"].iloc[-1])
    high_60d = float(price_df["Close"].tail(60).max())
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

    if trade_style == "long_hold":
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
            liquidity_ok=liquidity_ok,
            avg_daily_volume=safe_avg_vol,
            trailing_stop_base=round(current_price * 0.90, 2),
            trailing_stop_base_label="警戒ライン (−10%)",
            trailing_stop_high=round(current_price * 0.85, 2),
            trailing_stop_high_label="撤退検討 (−15%)",
            warnings=warnings_list,
        )

    return RiskInfo(
        liquidity_ok=liquidity_ok,
        avg_daily_volume=safe_avg_vol,
        trailing_stop_base=round(current_price * 0.93, 2) if not pd.isna(current_price) else None,
        trailing_stop_base_label="損切り目安 (−7%)",
        trailing_stop_high=round(high_60d * 0.90, 2) if not pd.isna(high_60d) else None,
        trailing_stop_high_label="高値から −10%",
        warnings=warnings_list,
    )
