import logging
import pandas as pd
from models import TechnicalResult
from services.analysis.utils import clamp, is_valid, safe_round, wilder_rsi

logger = logging.getLogger(__name__)


def analyze_technical(price_df: pd.DataFrame, trade_style: str) -> TechnicalResult:
    """
    テクニカル指標を計算し、スタイル別に満点が40.0点になるよう正規化して評価する。
    配点内訳:
      - 共通指標(25点): RS(5) + RVOL(10) + RSI(5) + MACD(5) (+ BB反発補助)
      - スタイル別トレンド(15点): 計40.0点満点（データ欠損分は max_score から控除）
    """
    result = TechnicalResult()
    score = 0.0
    reasons: list[str] = []
    data_missing = 0.0

    try:
        closes = price_df["Close"]
        volumes = price_df["Volume"] if "Volume" in price_df.columns else pd.Series(0, index=price_df.index)
        highs = price_df["High"] if "High" in price_df.columns else closes
        lows = price_df["Low"] if "Low" in price_df.columns else closes

        cur = float(closes.iloc[-1])
        result.current_price = safe_round(cur, 2)

        ema9 = closes.ewm(span=9, adjust=False).mean()
        ema20 = closes.ewm(span=20, adjust=False).mean()
        ema50 = closes.ewm(span=50, adjust=False).mean()
        ema75 = closes.ewm(span=75, adjust=False).mean()
        has_ema200 = len(closes) >= 200
        ema200 = closes.ewm(span=200, adjust=False).mean() if has_ema200 else None

        e9 = float(ema9.iloc[-1])
        e20 = float(ema20.iloc[-1])
        e50 = float(ema50.iloc[-1])
        e75 = float(ema75.iloc[-1])
        e200 = float(ema200.iloc[-1]) if ema200 is not None else None

        result.ema9 = safe_round(e9, 2)
        result.ema20 = safe_round(e20, 2)
        result.ema50 = safe_round(e50, 2)
        result.ema75 = safe_round(e75, 2)
        # 200本未満では EMA200 を算出できないため None とする（EMA75 での代用は誤判定の原因になる）
        result.ema200 = safe_round(e200, 2) if e200 is not None else None
        result.above_ema75 = cur > e75

        if len(ema9) >= 2:
            prev_e9 = float(ema9.iloc[-2])
            prev_e20 = float(ema20.iloc[-2])
            result.golden_cross = (prev_e9 <= prev_e20) and (e9 > e20)

        # 1. Relative Strength (5点)
        if len(closes) >= 20:
            stock_perf = cur / float(closes.iloc[-20]) - 1.0
            if stock_perf > 0.05:
                score += 5.0
                reasons.append(f"✅ 直近20日モメンタム強 (+{stock_perf * 100:.1f}%)")
            elif stock_perf > 0:
                score += 2.5
                reasons.append(f"✅ 直近20日プラス推移 (+{stock_perf * 100:.1f}%)")
        else:
            data_missing += 5.0
            reasons.append("・ RSデータ（直近20日）不足")

        # 2. Relative Volume RVOL (10点) — 当日を除く直近20本の平均出来高と比較
        rvol = None
        if len(volumes) >= 21:
            avg_vol_20 = float(volumes.iloc[-21:-1].mean())
            if avg_vol_20 > 0:
                rvol = float(volumes.iloc[-1]) / avg_vol_20
                result.volume_ratio = safe_round(rvol, 2)
                result.volume_surge = bool(rvol >= 1.8)
                if rvol >= 2.0:
                    score += 10.0
                    reasons.append(f"✅ RVOL {rvol:.1f}x（強い資金流入）")
                elif rvol >= 1.5:
                    score += 6.0
                    reasons.append(f"✅ RVOL {rvol:.1f}x（出来高増加トレンド）")
                elif rvol >= 1.2:
                    score += 3.0
                    reasons.append(f"✅ RVOL {rvol:.1f}x（出来高改善）")
            else:
                data_missing += 10.0
                reasons.append("・ RVOLデータ不足（出来高0）")
        else:
            data_missing += 10.0
            reasons.append("・ RVOLデータ不足（期間不足）")

        # 3. スタイル別トレンド (15点)
        if trade_style == "long_hold":
            if has_ema200 and e200 is not None:
                if cur > e200:
                    score += 8.0
                    reasons.append("✅ 200日移動平均線上（長期上昇トレンド）")
                if len(ema200) > 25:
                    slope = (e200 / float(ema200.iloc[-26]) - 1.0) * 100.0
                    if slope > 0:
                        score += 4.0
                        reasons.append(f"✅ 200日線が右肩上がり (+{slope:.2f}%)")
                if len(closes) >= 240:
                    high_52w = float(closes.tail(240).max())
                    dist_from_high = (cur / high_52w - 1.0) * 100.0
                    if -25.0 <= dist_from_high <= -10.0:
                        score += 3.0
                        reasons.append(f"✅ 52週高値から {dist_from_high:.1f}%（長期の押し目水準）")
                    elif dist_from_high < -30.0:
                        score -= 3.0
                        reasons.append(f"⚠️ 52週高値から {dist_from_high:.1f}%（大幅下落局面に注意）")
            else:
                data_missing += 15.0
                reasons.append("・ 長期トレンド(200日)データ不足")

        elif trade_style == "swing":
            if len(closes) >= 50:
                slope_e50 = (e50 / float(ema50.iloc[-16]) - 1.0) * 100.0 if len(ema50) >= 16 else 0.0
                if cur > e50:
                    score += 6.0
                    reasons.append("✅ 価格 > EMA50（中期上昇トレンド）")
                else:
                    score -= 4.0
                    reasons.append("❌ 価格 < EMA50（中期調整局面）")

                if e20 > e50:
                    score += 4.0
                    reasons.append("✅ EMA20 > EMA50（短期強気配置）")
                else:
                    score -= 3.0
                    reasons.append("❌ EMA20 < EMA50（短期弱気配置）")

                if float(lows.iloc[-1]) <= e20 and cur > e20:
                    score += 3.0
                    reasons.append("✅ EMA20での反発（押し目買いサイン）")

                if slope_e50 > 0:
                    score += 2.0
                    reasons.append(f"✅ EMA50が上向き (+{slope_e50:.2f}%)")
            else:
                data_missing += 15.0
                reasons.append("・ 中期トレンド(50日)データ不足")

        elif trade_style == "day":
            if len(closes) >= 50:
                if e9 > e20 > e50:
                    score += 6.0
                    reasons.append("✅ EMA9 > 20 > 50（パーフェクトオーダー）")
                elif e9 < e20 < e50:
                    score -= 6.0
                    reasons.append("❌ EMA9 < 20 < 50（下降パーフェクトオーダー）")

                if cur > e20:
                    score += 4.0
                    reasons.append("✅ 価格 > EMA20（押し目ゾーン上部）")
                else:
                    score -= 4.0
                    reasons.append("❌ 価格 < EMA20（戻り売りゾーン）")

                if float(lows.iloc[-1]) <= e9 and cur > e9:
                    score += 3.0
                    reasons.append("✅ EMA9での反発（強い短期初動）")

                if is_valid(rvol) and rvol >= 1.5:
                    score += 2.0
                    reasons.append(f"✅ 短期RVOL高水準 ({rvol:.1f}x)")
            else:
                data_missing += 15.0
                reasons.append("・ 短期トレンド(50本)データ不足")

        # 4. RSI (5点)
        rsi_ser = wilder_rsi(closes, 14)
        rsi = float(rsi_ser.iloc[-1])
        result.rsi = safe_round(rsi, 1)

        if is_valid(result.rsi):
            if trade_style == "long_hold":
                if rsi < 38:
                    score += 5.0
                    reasons.append(f"✅ RSI売られすぎ圏内 {rsi:.0f}（仕込み好機）")
                elif 38 <= rsi <= 62:
                    score += 3.5
                    reasons.append(f"✅ RSI安定水準 {rsi:.0f}")
                elif rsi > 72:
                    reasons.append(f"⚠️ RSI過熱気味 {rsi:.0f}")
            else:
                if 40 <= rsi <= 65:
                    score += 5.0
                    reasons.append(f"✅ RSI良好 {rsi:.0f}")
                elif rsi > 70:
                    score += 1.5
                    reasons.append(f"⚠️ RSI過熱 {rsi:.0f}")
                elif rsi < 30:
                    reasons.append(f"⚠️ RSI売られすぎ {rsi:.0f}")
        else:
            data_missing += 5.0
            reasons.append("・ RSIデータなし（スコア対象外）")

        # 5. MACD (5点)
        ema12 = closes.ewm(span=12, adjust=False).mean()
        ema26 = closes.ewm(span=26, adjust=False).mean()
        macd = ema12 - ema26
        signal = macd.ewm(span=9, adjust=False).mean()

        result.macd = safe_round(macd.iloc[-1], 2)
        result.macd_signal = safe_round(signal.iloc[-1], 2)
        if is_valid(result.macd) and is_valid(result.macd_signal):
            if result.macd > result.macd_signal:
                score += 5.0
                reasons.append("✅ MACDゴールデンクロス継続")
        else:
            data_missing += 5.0
            reasons.append("・ MACDデータなし（スコア対象外）")

        # 6. ボリンジャーバンド（過熱・反発サイン表示＋小幅補正）
        sma20 = closes.rolling(window=20).mean()
        std20 = closes.rolling(window=20).std()
        upper = sma20 + (std20 * 2)
        lower = sma20 - (std20 * 2)

        result.bollinger_upper = safe_round(upper.iloc[-1], 2)
        result.bollinger_lower = safe_round(lower.iloc[-1], 2)
        if is_valid(result.bollinger_upper) and is_valid(result.bollinger_lower):
            if cur > result.bollinger_upper:
                reasons.append("⚠️ ボリンジャーバンド+2σ超え（短期過熱）")
            elif cur < result.bollinger_lower:
                score += 2.0
                reasons.append("✅ ボリンジャーバンド-2σ到達（自律反発期待）")

        # 7. VWAP (直近14期間近似)
        typical_price = (closes + highs + lows) / 3.0
        vwap_ser = (typical_price * volumes).rolling(window=14).sum() / (volumes.rolling(window=14).sum() + 1e-9)
        result.vwap = safe_round(vwap_ser.iloc[-1], 2)

    except Exception as exc:
        logger.error("Error in analyze_technical: %s", type(exc).__name__)
        reasons.append("・ 一部のテクニカル指標計算をスキップしました")

    result.max_score = max(0.0, 40.0 - data_missing)
    result.score = round(clamp(score, 0.0, result.max_score), 1)
    result.reasons = reasons
    return result
