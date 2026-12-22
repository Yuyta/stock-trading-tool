from typing import Any, Dict, Optional
import pandas as pd

from models import AccumulationResult, MacroResult
from services.analysis.utils import clamp, is_valid, sector_matches, wilder_rsi


def _get_signal_label(score: float, style: str) -> Optional[str]:
    thresholds = {
        "long_hold": [(28, "Strong"), (20, "候補"), (10, "監視")],
        "swing": [(30, "初動確定"), (22, "強候補"), (15, "監視")],
        "day": [(32, "即エントリー候補"), (24, "チャンス"), (15, "注意")],
    }
    for threshold, label in thresholds.get(style, thresholds["swing"]):
        if score >= threshold:
            return label
    return None


def analyze_accumulation(
    price_df: pd.DataFrame,
    fund_data: Optional[Dict[str, Any]],
    macro: MacroResult,
    trade_style: str,
    jp_stock: bool,
    liquidity_ok: Optional[bool],
    live_price: Optional[float] = None,
) -> AccumulationResult:
    """price_df は確定した足だけ。live_price は取引時間中の現在値で、急変・急落の警戒にだけ使う。"""
    stoppers: list[str] = []
    triggered_conditions: list[str] = []

    closes = price_df["Close"]
    volumes = price_df["Volume"] if "Volume" in price_df.columns else None

    latest_price = live_price if live_price is not None else float(closes.iloc[-1])

    is_high_drop = False
    if len(closes) >= 60:
        high_60 = float(closes.tail(60).max())
        if high_60 > 0 and (latest_price / high_60 - 1.0) * 100.0 < -20.0:
            is_high_drop = True
            if trade_style != "long_hold":
                stoppers.append("直近高値から-20%以上下落")

    if liquidity_ok is False:
        stoppers.append("低流動性銘柄")

    if len(closes) >= 2 and float(closes.iloc[-2]) > 0:
        change = (float(closes.iloc[-1]) / float(closes.iloc[-2]) - 1.0) * 100.0
        if abs(change) >= 5.0:
            stoppers.append(f"大幅ギャップ発生 ({change:.1f}%)")

    if live_price is not None and float(closes.iloc[-1]) > 0:
        live_change = (live_price / float(closes.iloc[-1]) - 1.0) * 100.0
        if abs(live_change) >= 5.0:
            stoppers.append(f"直近の急変 ({live_change:+.1f}%)")

    if volumes is not None and len(volumes) >= 25:
        vol_ma5 = volumes.rolling(5).mean()
        vol_ma25 = volumes.rolling(25).mean()
        v5 = float(vol_ma5.iloc[-1])
        v25 = float(vol_ma25.iloc[-1])
        if len(vol_ma5) >= 4:
            is_falling = all(vol_ma5.iloc[i] < vol_ma5.iloc[i - 1] for i in range(-1, -4, -1))
            if v5 < v25 and is_falling:
                stoppers.append("出来高減少トレンド")

    if stoppers:
        return AccumulationResult(
            score=0,
            stopped=True,
            stoppers=stoppers,
            reasons=["ストッパー条件に該当したため、先回り検知を無効化しました。"],
        )

    weights = {
        "long_hold": {"div": 8, "sec": 6, "sqz": 4, "vol": 4, "tra": 4, "val": 14},
        "swing": {"div": 12, "sec": 8, "sqz": 6, "vol": 6, "tra": 6, "val": 2},
        "day": {"div": 10, "sec": 2, "sqz": 10, "vol": 12, "tra": 6, "val": 0},
    }
    w = weights.get(trade_style, weights["swing"])

    res = AccumulationResult()
    l6_max_missing = 0.0
    valid_conditions_count = 5 if trade_style == "day" else 6

    ema5 = closes.ewm(span=5, adjust=False).mean()
    ema20 = closes.ewm(span=20, adjust=False).mean()

    rsi_ser = wilder_rsi(closes, 14)

    # 1. ダイバージェンス
    div_score = 0.0
    if len(rsi_ser) >= 20:
        curr_rsi = float(rsi_ser.iloc[-1])
        if curr_rsi > 60:
            valid_conditions_count -= 1
        else:
            price_tail = closes.tail(20)
            p_low = float(price_tail.min())
            low_idx = price_tail.idxmin()
            rsi_at_low = float(rsi_ser.loc[low_idx])
            curr_p = float(closes.iloc[-1])
            cond_a = p_low > 0 and ((curr_p <= p_low) or (curr_p / p_low - 1.0 <= 0.03))
            cond_b = curr_rsi >= rsi_at_low + 5.0
            cond_c = all(rsi_ser.iloc[i] > rsi_ser.iloc[i - 1] for i in range(-1, -4, -1))
            if cond_a and cond_b and cond_c:
                div_score = w["div"] * 1.0
                triggered_conditions.append("ダイバージェンス")
                res.reasons.append("✅ 価格の安値更新に対しRSIが上昇（強気ダイバージェンス）")
            elif cond_a and cond_b:
                div_score = w["div"] * 0.6
                triggered_conditions.append("ダイバージェンス (弱)")
                res.reasons.append("⚠️ RSIの底打ち傾向を検知（軽微なダイバージェンス）")
    else:
        valid_conditions_count -= 1
        l6_max_missing += w["div"]
    res.divergence_score = round(div_score, 1)

    # 2. セクター乖離
    sec_score = 0.0
    sector_name = fund_data.get("sector") if fund_data else None
    industry_name = fund_data.get("industry") if fund_data else None
    macro_strong = macro.strong_sectors if hasattr(macro, "strong_sectors") else []
    if is_valid(sector_name) and macro_strong and len(closes) >= 20 and float(closes.iloc[-20]) > 0:
        is_strong_sector = sector_matches(macro_strong, sector_name, industry_name, jp_stock)
        perf = (float(closes.iloc[-1]) / float(closes.iloc[-20]) - 1.0) * 100.0
        if is_strong_sector and -3.0 <= perf <= 0.0:
            sec_score = w["sec"] * 1.0
            triggered_conditions.append("セクター乖離")
            res.reasons.append(f"✅ セクター({sector_name})は資金流入中だが、株価はまだ押し目圏")
    else:
        valid_conditions_count -= 1
        l6_max_missing += w["sec"]
    res.sector_gap_score = round(sec_score, 1)

    # 3. ボラティリティ収縮
    sqz_score = 0.0
    if len(closes) >= 30:
        sma20 = closes.rolling(20).mean()
        std20 = closes.rolling(20).std()
        bandwidth = (std20 * 4.0) / sma20
        bw_ma30 = bandwidth.rolling(30).mean()
        curr_bw = float(bandwidth.iloc[-1])
        avg_bw = float(bw_ma30.iloc[-1])
        if is_valid(curr_bw) and is_valid(avg_bw) and curr_bw < avg_bw * 0.8:
            sqz_days = 0
            for i in range(-1, -min(len(bandwidth), 30), -1):
                if bandwidth.iloc[i] < bw_ma30.iloc[i] * 0.8:
                    sqz_days += 1
                else:
                    break
            if sqz_days >= 5:
                sqz_score = w["sqz"] * 1.0
                triggered_conditions.append("ボラ収縮 (強継続)")
                res.reasons.append(f"✅ ボラティリティ収縮（{sqz_days}日間）— 大きな値動きの前兆")
            elif sqz_days >= 3:
                sqz_score = w["sqz"] * 0.5
                triggered_conditions.append("ボラ収縮")
                res.reasons.append("⚠️ ボラティリティの低下傾向（エネルギー蓄積中）")
    else:
        valid_conditions_count -= 1
        l6_max_missing += w["sqz"]
    res.volatility_squeeze_score = round(sqz_score, 1)

    # 4. 出来高トレンド
    vol_score = 0.0
    if volumes is not None and len(volumes) >= 25:
        is_invalid_vol = any(
            volumes.iloc[i - 1] > 0 and volumes.iloc[i] > volumes.iloc[i - 1] * 2.0
            for i in range(-1, -min(len(volumes), 6), -1)
        )
        if is_invalid_vol:
            valid_conditions_count -= 1
        else:
            vol_ma5 = volumes.rolling(5).mean()
            vol_ma25 = volumes.rolling(25).mean()
            cond_a = float(vol_ma5.iloc[-1]) > float(vol_ma25.iloc[-1])
            cond_b = all(vol_ma5.iloc[i] > vol_ma5.iloc[i - 1] for i in range(-1, -4, -1))
            if cond_a and cond_b:
                vol_score = w["vol"] * 1.0
                triggered_conditions.append("出来高トレンド")
                res.reasons.append("✅ 出来高が緩やかに増加し、資金流入の兆し")
            elif cond_a:
                vol_score = w["vol"] * 0.4
                triggered_conditions.append("出来高トレンド (弱)")
                res.reasons.append("⚠️ 平均以上の出来高が継続中")
    else:
        valid_conditions_count -= 1
        l6_max_missing += w["vol"]
    res.volume_trend_score = round(vol_score, 1)

    # 5. 初動トレンド
    tra_score = 0.0
    if len(closes) >= 20:
        if all(ema5.iloc[i] > ema20.iloc[i] for i in range(-1, -4, -1)):
            valid_conditions_count -= 1
        else:
            e5 = float(ema5.iloc[-1])
            e20 = float(ema20.iloc[-1])
            gap = abs(e5 / e20 - 1.0) if e20 > 0 else 1.0
            is_shrinking = all(
                abs(ema5.iloc[i] / ema20.iloc[i] - 1.0) < abs(ema5.iloc[i - 1] / ema20.iloc[i - 1] - 1.0)
                for i in range(-1, -4, -1)
                if ema20.iloc[i] > 0 and ema20.iloc[i - 1] > 0
            )
            if gap < 0.01 or is_shrinking:
                tra_score = w["tra"] * 1.0
                triggered_conditions.append("初動トレンド (接近)")
                res.reasons.append("✅ 短期・中期移動平均線が収束（転換の初動候補）")
    else:
        valid_conditions_count -= 1
        l6_max_missing += w["tra"]
    res.early_trend_score = round(tra_score, 1)

    # 6. 割安成長
    val_score = 0.0
    l6_val_weight = w["val"]
    if trade_style != "day" and fund_data is not None:
        per = fund_data.get("per")
        growth = fund_data.get("op_income_growth_avg")
        if is_valid(growth) and float(growth) < -100:
            valid_conditions_count -= 1
            l6_max_missing += l6_val_weight
        elif is_valid(per) and float(per) > 0:
            per_f = float(per)
            threshold = 15.0 if jp_stock else 20.0
            cond_a = per_f < threshold
            cond_b = is_valid(growth) and float(growth) > 10.0
            if cond_a and cond_b:
                val_score = l6_val_weight * 1.0
                triggered_conditions.append("割安成長")
                res.reasons.append(f"✅ 低PER({per_f:.1f})かつ高成長({float(growth):.1f}%)の割安成長株")
            elif cond_a:
                val_score = l6_val_weight * 0.35
                triggered_conditions.append("割安成長 (低PER)")
                res.reasons.append(f"✅ 割安なバリュエーション水準 (PER: {per_f:.1f})")
            elif cond_b:
                val_score = l6_val_weight * 0.35
                triggered_conditions.append("割安成長 (高成長)")
                res.reasons.append(f"✅ 高い営業利益成長率 ({float(growth):.1f}%) を維持")
        else:
            valid_conditions_count -= 1
            l6_max_missing += l6_val_weight
    res.value_growth_score = round(val_score, 1)

    # コンボボーナス
    combo_bonus = 0.0
    div_tr = any("ダイバージェンス" in c for c in triggered_conditions)
    vol_tr = any("出来高トレンド" in c for c in triggered_conditions)
    sqz_tr = any("ボラ収縮" in c for c in triggered_conditions)
    if div_tr and vol_tr:
        combo_bonus += 3.0
    if div_tr and vol_tr and sqz_tr:
        combo_bonus += 3.0
    res.combo_bonus = min(6.0, combo_bonus)

    total = (
        res.divergence_score
        + res.sector_gap_score
        + res.volatility_squeeze_score
        + res.volume_trend_score
        + res.early_trend_score
        + res.value_growth_score
        + res.combo_bonus
    )
    res.max_score = max(0.0, 40.0 - l6_max_missing)
    res.score = round(clamp(total, 0.0, res.max_score), 1)
    res.triggered_conditions = triggered_conditions

    # 信頼性・バランス補正を統合スコア計算前に確定させる（バグ修正）
    has_funda = any("割安成長" in c for c in triggered_conditions)
    has_supply = any(
        c in {"出来高トレンド", "ボラ収縮 (強継続)", "ダイバージェンス"} for c in triggered_conditions
    )
    res.has_funda = has_funda
    res.has_supply = has_supply

    if len(triggered_conditions) < 3 and res.score > 0:
        res.is_reliable = False
        res.score = round(max(0.0, res.score - 5.0), 1)
        res.reasons.append("⚠️ 先回り検知の該当項目が3未満のため、信頼性補正(-5点)を適用")
    else:
        res.is_reliable = True

    if not (has_funda and has_supply) and res.score >= 30.0:
        res.score = round(res.score * 0.9, 1)
        res.reasons.append("⚠️ ファンダ・需給の片方が不足しているため高評価に0.9倍補正を適用")

    res.confidence = round((len(triggered_conditions) / valid_conditions_count) * 100.0, 1) if valid_conditions_count > 0 else 0.0
    res.signal_label = _get_signal_label(res.score, trade_style)

    if trade_style == "long_hold" and is_high_drop:
        if res.score < 20.0:
            res.stopped = True
            res.stoppers.append("直近高値から-20%以上下落 (先回りスコア20未満のため停止)")
            res.score = 0.0
            res.reasons.append("⚠️ 高値から大幅下落かつ先回りシグナル弱いため仕込みを見送り")
        else:
            res.reasons.append("✅ 高値から20%以上下落していますが、先回りスコアが高いため仕込み候補として評価")

    if res.combo_bonus > 0 and not res.stopped:
        res.reasons.append(f"✅ コンボボーナス +{res.combo_bonus:.0f}点適用")

    return res
