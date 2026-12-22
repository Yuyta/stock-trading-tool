import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd

from data_fetcher import fetch_fundamentals, fetch_price_history, is_jp_stock, normalize_jp_symbol
from models import (
    AnalysisResult,
    AnalyzeRequest,
    ChartDataPoint,
    FundamentalResult,
    IncomeResult,
    MacroResult,
    SplitEvent,
)
from services.analysis.accumulation import analyze_accumulation
from services.analysis.bars import split_live_bar
from services.analysis.fundamental import (
    fundamental_unavailable,
    fundamental_unavailable_day,
    score_fundamental,
)
from services.analysis.income import score_income
from services.analysis.macro import FX_MILD_MOVE_PCT, FX_STRONG_MOVE_PCT, analyze_macro
from services.analysis.qualitative import score_qualitative
from services.analysis.risk import build_risk_info
from services.analysis.technical import analyze_technical
from services.analysis.utils import clamp, classify_fx_sensitivity, sector_matches
from services.splits import splits_from_series

logger = logging.getLogger(__name__)

_INTRADAY = {"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h"}

# J-Quants を使えなかった理由（キーは設定されているのに反映されない状態を、利用者が気付けるようにする）
_JQUANTS_NOTICES = {
    "invalid_key": "⚠️ J-QuantsのAPIキーが無効です。V1のリフレッシュトークンは2026年6月に廃止されたため、V2のAPIキーを設定してください（今回はYahoo Financeの値を使用）",
    "rate_limited": "⚠️ J-Quantsの利用回数の上限に達しました。2分ほど待ってから再分析してください（今回はYahoo Financeの値を使用）",
    "error": "⚠️ J-Quantsに接続できませんでした（今回はYahoo Financeの値を使用）",
    "no_data": "・ J-Quantsにこの銘柄の通期決算がないため、Yahoo Financeの値を使用しています",
    "ok": "・ J-Quantsの通期決算が古いか期間が足りないため、Yahoo Financeの値を優先しています",
}


def _build_chart_data(price_df: pd.DataFrame, timeframe: str) -> List[ChartDataPoint]:
    chart_data: List[ChartDataPoint] = []
    if price_df is None or price_df.empty:
        return chart_data

    closes = price_df["Close"]
    volumes = price_df["Volume"] if "Volume" in price_df.columns else pd.Series(0, index=price_df.index)
    ema9_ser = closes.ewm(span=9, adjust=False).mean()
    ema20_ser = closes.ewm(span=20, adjust=False).mean()
    ema50_ser = closes.ewm(span=50, adjust=False).mean()
    ema75_ser = closes.ewm(span=75, adjust=False).mean()
    ema200_ser = closes.ewm(span=200, adjust=False).mean() if len(closes) >= 200 else None
    sma20 = closes.rolling(window=20).mean()
    std20 = closes.rolling(window=20).std()

    df_all = pd.DataFrame({
        "Close": closes,
        "Volume": volumes,
        "ema9": ema9_ser,
        "ema20": ema20_ser,
        "ema50": ema50_ser,
        "ema75": ema75_ser,
        "ema200": ema200_ser if ema200_ser is not None else [float("nan")] * len(closes),
        "upper": sma20 + (std20 * 2.0),
        "lower": sma20 - (std20 * 2.0),
    })

    intraday = timeframe in _INTRADAY
    for idx, row in df_all.tail(100).iterrows():
        time_str = idx.strftime("%m-%d %H:%M") if intraday else idx.strftime("%m-%d")
        chart_data.append(
            ChartDataPoint(
                time=time_str,
                price=round(float(row["Close"]), 2),
                volume=round(float(row["Volume"]), 0) if not pd.isna(row["Volume"]) else None,
                ema9=round(float(row["ema9"]), 2) if not pd.isna(row["ema9"]) else None,
                ema20=round(float(row["ema20"]), 2) if not pd.isna(row["ema20"]) else None,
                ema50=round(float(row["ema50"]), 2) if not pd.isna(row["ema50"]) else None,
                ema75=round(float(row["ema75"]), 2) if not pd.isna(row["ema75"]) else None,
                ema200=round(float(row["ema200"]), 2) if not pd.isna(row["ema200"]) else None,
                bollinger_upper=round(float(row["upper"]), 2) if not pd.isna(row["upper"]) else None,
                bollinger_lower=round(float(row["lower"]), 2) if not pd.isna(row["lower"]) else None,
            )
        )
    return chart_data


def _fx_adjustment(usdjpy_change_20d: Optional[float], sector: Any, industry: Any) -> tuple[float, Optional[str]]:
    """
    USD/JPY の20営業日トレンド（+:円安 / −:円高）と業種の為替感応度から、日本株のファンダ補正点を返す。
      - 輸出・海外売上型: 円安で加点 / 円高で減点
      - 輸入コスト・内需型: 円安で減点 / 円高で加点
      - 中立業種: 補正なし（参考表示のみ）
    """
    if usdjpy_change_20d is None or abs(usdjpy_change_20d) < FX_MILD_MOVE_PCT:
        return 0.0, None

    weak_yen = usdjpy_change_20d > 0
    magnitude = 5.0 if abs(usdjpy_change_20d) >= FX_STRONG_MOVE_PCT else 2.5
    move = f"{'円安' if weak_yen else '円高'}(USD/JPY 20日 {usdjpy_change_20d:+.1f}%)"
    sensitivity = classify_fx_sensitivity(sector, industry)

    if sensitivity == "exporter":
        if weak_yen:
            return magnitude, f"✅ マクロ影響: {move}は輸出・海外売上型の業種に追い風 (+{magnitude:.1f}点)"
        return -magnitude, f"❌ マクロ影響: {move}は輸出・海外売上型の業種に逆風 (−{magnitude:.1f}点)"
    if sensitivity == "importer":
        if weak_yen:
            return -magnitude, f"❌ マクロ影響: {move}で輸入コスト増・内需型の業種に逆風 (−{magnitude:.1f}点)"
        return magnitude, f"✅ マクロ影響: {move}で輸入コスト減・内需型の業種に追い風 (+{magnitude:.1f}点)"
    return 0.0, f"・ マクロ参考: {move}（為替感応度が中立的な業種のため補正なし）"


def _build_summary_points(
    trade_style: str,
    final_signal: str,
    normalized_score: float,
    macro: MacroResult,
    fundamental: Optional[FundamentalResult],
    income: Optional[IncomeResult],
    technical,
    stoppers_active: list[str],
    risk,
) -> list[str]:
    style_label = {"long_hold": "長期保有・将来性重視", "swing": "スイング（数週〜数ヶ月）", "day": "デイトレ（短期）"}.get(
        trade_style, trade_style
    )
    points = [f"総合判定は「{final_signal}」（{style_label}基準で {normalized_score:.0f}点 / 100点）です。"]
    strengths: list[str] = []
    cautions: list[str] = []
    if trade_style == "long_hold" and fundamental:
        if fundamental.future_outlook:
            outlook = f"将来性・財務健全性は「{fundamental.future_outlook}」です。"
            (cautions if "慎重" in fundamental.future_outlook else strengths).append(outlook)
        if income and income.dividend_yield is not None:
            div_msg = f"配当利回り {income.dividend_yield:.2f}%"
            if income.dividend_streak_years and income.dividend_streak_years >= 2:
                div_msg += f"（直近{income.dividend_streak_years}年減配なし）"
            if income.dividend_cut_recent:
                cautions.append(div_msg + "（直近の減配傾向に注意）。")
            else:
                strengths.append(div_msg + "。")
    if technical and technical.reasons:
        positive = next((r for r in technical.reasons if r.startswith("✅")), None)
        negative = next((r for r in technical.reasons if r.startswith("❌") or r.startswith("⚠️")), None)
        if positive and not strengths:
            strengths.append(f"テクニカル: {positive.lstrip('✅ ').strip()}")
        if negative:
            cautions.append(negative.lstrip("❌⚠️ ").strip())

    if stoppers_active:
        cautions.insert(0, f"警戒理由: {', '.join(stoppers_active)}。")
    elif not macro.passed:
        cautions.insert(0, f"市場環境: {macro.block_reason or 'マクロ指標が警戒水準'}。")

    points.append(f"強み: {strengths[0] if strengths else '取得できた指標をもとに各レイヤーを評価しました。'}")
    points.append(f"注意点: {cautions[0] if cautions else '指標は将来の株価や配当を保証しません。'}")

    if risk and risk.expected_ranges:
        r = risk.expected_ranges[-1]
        points.append(
            f"予想レンジ: {r.horizon_days}営業日後は {_price_text(r.low)}〜{_price_text(r.high)}"
            f"（{r.low_pct:+.1f}%〜{r.high_pct:+.1f}%）に約{r.confidence_pct}%の確率で収まる見込み"
        )
    if risk and risk.trailing_stop_base is not None:
        points.append(f"リスク管理目安: {risk.trailing_stop_base_label} = {risk.trailing_stop_base:,.2f}")
    else:
        points.append("リスク管理目安: 現在のデータでは価格ベースの撤退ラインを算出できませんでした。")

    return points


def _price_text(value: float) -> str:
    return f"{value:,.0f}" if value >= 1000 else f"{value:,.2f}"


def _analysis_mode(trade_style: str, has_gemini: bool, has_jquants: bool, jp_stock: bool) -> str:
    if trade_style == "day":
        return "デイトレモード"
    if has_gemini and (has_jquants or not jp_stock):
        return "フルモード"
    if has_gemini or has_jquants:
        return "標準モード"
    return "基本モード"


def analyze(request: AnalyzeRequest) -> AnalysisResult:
    symbol = request.symbol.strip().upper()
    logger.info("Analyzing %s (Style: %s, Timeframe: %s)", symbol, request.trade_style, request.timeframe)
    has_jquants = bool(request.jquants_api_key)
    has_gemini = bool(request.gemini_api_key)
    jp_stock = is_jp_stock(symbol)
    if jp_stock:
        # "7203" / "7203.JP" → "7203.T" に統一（フロントの通貨判定・履歴の表記ゆれ防止）
        symbol = normalize_jp_symbol(symbol)

    analysis_mode = _analysis_mode(request.trade_style, has_gemini, has_jquants, jp_stock)

    # === Layer 1: Macro ===
    macro = analyze_macro()

    # === Price History ===
    price_df = fetch_price_history(symbol, request.timeframe)
    if price_df is not None and not price_df.empty:
        price_df = price_df.dropna(subset=["Close"])

    if price_df is None or price_df.empty:
        return AnalysisResult(
            symbol=symbol,
            signal="見送り",
            trade_style=request.trade_style,
            macro=macro,
            analysis_mode=analysis_mode,
            summary_points=[f"銘柄コード '{symbol}' の価格データを取得できませんでした。コードを確認してください。"],
            error=f"'{symbol}' のデータを取得できませんでした。銘柄コードを確認してください。",
        )

    # 取引時間中の未確定の足は出来高が途中までしかないため、判定は確定した足だけで行う。
    # 現在値は表示・損切りラインの起点・急変の警戒にだけ使う。
    full_df = price_df
    price_df, live_price = split_live_bar(full_df, symbol, request.timeframe)
    basis_date = price_df.index[-1].strftime("%Y-%m-%d %H:%M" if request.timeframe in _INTRADAY else "%Y-%m-%d")

    # === Liquidity Check ===
    avg_vol = price_df["Volume"].tail(20).mean() if "Volume" in price_df.columns else None
    avg_close = price_df["Close"].tail(20).mean() if "Close" in price_df.columns else None
    liquidity_ok = None
    if avg_vol is not None and avg_close is not None and not pd.isna(avg_vol) and not pd.isna(avg_close):
        daily_turnover = float(avg_vol) * float(avg_close)
        if request.trade_style == "day":
            threshold = 500_000_000 if jp_stock else 5_000_000
        else:
            threshold = 100_000_000 if jp_stock else 1_000_000
        liquidity_ok = daily_turnover >= threshold

    # === Layer 3: Technical (Raw) ===
    technical = analyze_technical(price_df, request.trade_style)
    raw_l3_today = technical.score

    # === Layer 2: Fundamental (+ Future/Health) ===
    fund_data: Optional[Dict[str, Any]] = None
    if request.trade_style == "day":
        fundamental = fundamental_unavailable_day()
    else:
        fund_data = fetch_fundamentals(symbol, request.jquants_api_key)
        is_jq = bool(fund_data.get("_jq_used"))
        if jp_stock and has_jquants and not is_jq:
            # キーはあるが使えなかったときは、J-Quants を使った分析と見分けられるようにする
            analysis_mode = _analysis_mode(request.trade_style, has_gemini, False, jp_stock)
        has_metrics = any(
            fund_data.get(k) is not None
            for k in ["per", "pbr", "roe", "op_income_growth_avg", "revenue_growth", "free_cash_flow"]
        )
        if not is_jq and not has_metrics:
            if jp_stock and not has_jquants:
                fundamental = fundamental_unavailable()
            else:
                fundamental = score_fundamental(fund_data, "不明 / 取得不可", jp_stock=jp_stock, trade_style=request.trade_style)
        else:
            data_source = "J-Quants + yfinance" if is_jq else "yfinance"
            fundamental = score_fundamental(fund_data, data_source, jp_stock=jp_stock, trade_style=request.trade_style)
            if jp_stock and not has_jquants:
                fundamental.reasons.append("・ J-QuantsのAPIキーを設定すると、日本株の財務に公式の通期決算を使えます")

        if jp_stock and has_jquants:
            if is_jq:
                fundamental.reasons.append(f"・ J-Quantsの通期決算（{fund_data.get('_jq_fy_end')}期まで）を使用")
            else:
                fundamental.reasons.append(_JQUANTS_NOTICES.get(fund_data.get("_jq_status"), _JQUANTS_NOTICES["error"]))

        # マクロ環境によるファンダメンタル補正（デイトレ以外のみ適用）
        per = fund_data.get("per")
        if per is not None and per > 30:
            if macro.us10y is not None and macro.us10y > 4.5:
                fundamental.sub_total -= 5.0
                fundamental.reasons.append(f"❌ マクロ影響: 米10年金利({macro.us10y:.2f}%)高止まりによるグロース株減点")
            if macro.nasdaq_below_ma75:
                fundamental.sub_total -= 5.0
                fundamental.reasons.append("❌ マクロ影響: NASDAQの75日線割れによるグロース環境悪化")

        if jp_stock:
            fx_delta, fx_reason = _fx_adjustment(
                macro.usdjpy_change_20d, fund_data.get("sector"), fund_data.get("industry")
            )
            fundamental.sub_total += fx_delta
            if fx_reason:
                fundamental.reasons.append(fx_reason)

        fundamental.sub_total = round(max(0.0, min(float(fundamental.max_score), float(fundamental.sub_total))), 1)

    # === Layer 4: Qualitative ===
    if fund_data is None:
        fund_data = fetch_fundamentals(symbol)
    qualitative = score_qualitative(
        fund_data,
        request.gemini_api_key if has_gemini else None,
        request.trade_style,
    )

    # === Layer 5: Income (long_hold only) ===
    income = score_income(fund_data, jp_stock) if request.trade_style == "long_hold" else None

    # === Layer 6: Accumulation (減点・バランス補正も内部完結済み) ===
    accumulation = None
    try:
        accumulation = analyze_accumulation(
            price_df, fund_data, macro, request.trade_style, jp_stock, liquidity_ok, live_price
        )
    except Exception as exc:
        logger.error("Error in analyze_accumulation: %s", type(exc).__name__)

    # === 統合ウェイト・減衰・ストッパー ===
    current_price = float(price_df["Close"].iloc[-1])

    if request.trade_style == "long_hold":
        # 長期保有：ファンダ＋将来性(L2)と配当持続性(L5)を主軸、短期需給(L6/L3)は補助
        weights = {"l2": 1.6, "l5": 1.5, "l4": 1.0, "l6": 0.9, "l3": 0.7}
    elif request.trade_style == "day":
        weights = {"l2": 0.0, "l5": 0.0, "l4": 1.0, "l6": 0.84, "l3": 1.3}
    else:
        weights = {"l2": 1.0, "l5": 0.0, "l4": 1.0, "l6": 1.2, "l3": 1.0}

    l6_score = accumulation.score if accumulation else 0.0
    l3_score = raw_l3_today

    # 短期/スイングでの L6 不足時の L3 減衰
    if request.trade_style != "long_hold" and l6_score < 15:
        l3_score *= 0.85
        if accumulation:
            accumulation.reasons.append("⚠️ 先回り検知スコアが低い(15未満)ため、テクニカル評価を0.85倍に調整")

    stoppers_active: list[str] = []
    rvol_val = technical.volume_ratio if technical.volume_ratio is not None else 1.0

    if request.trade_style == "long_hold":
        if technical.ema200 is not None:
            ema200_ser = price_df["Close"].ewm(span=200, adjust=False).mean()
            if len(ema200_ser) >= 26 and float(ema200_ser.iloc[-26]) > 0:
                slope_val = float(ema200_ser.iloc[-1]) / float(ema200_ser.iloc[-26]) - 1.0
                if slope_val < -0.005 and current_price < technical.ema200:
                    is_exception = bool(
                        accumulation
                        and l6_score >= 25
                        and rvol_val >= 1.3
                        and any(x in {"ボラ収縮 (強継続)", "ボラ収縮", "ダイバージェンス"} for x in accumulation.triggered_conditions)
                    )
                    if not is_exception:
                        stoppers_active.append("200日線が明確に下向きかつ価格が200日線以下（長期下降トレンド）")
                    else:
                        accumulation.reasons.append("✅ ストッパー解除：強力な先回りサインに基づき長期下落局面でも仕込み許可")
                elif current_price < technical.ema200 and not stoppers_active:
                    l3_score *= 0.8
                    technical.reasons.append("⚠️ 長期トレンド下（EMA200未満）のため、テクニカル評価を0.8倍に調整")

    elif request.trade_style == "swing":
        if technical.ema50 is not None and technical.ema200 is not None:
            ema50_ser = price_df["Close"].ewm(span=50, adjust=False).mean()
            ema200_ser = price_df["Close"].ewm(span=200, adjust=False).mean()
            if len(ema200_ser) >= 16 and float(ema200_ser.iloc[-16]) > 0:
                slope_e200 = float(ema200_ser.iloc[-1]) / float(ema200_ser.iloc[-16]) - 1.0
                if slope_e200 < 0 and current_price < technical.ema50:
                    is_exception = l6_score >= 25 and rvol_val >= 1.2
                    if not is_exception:
                        stoppers_active.append("EMA200下向き かつ 価格がEMA50以下（中期下落局面）")
                    elif accumulation:
                        accumulation.reasons.append("✅ ストッパー解除：強力な先回りサインと出来高増加により仕込み許可")
                if current_price < technical.ema200 and not stoppers_active:
                    l3_score *= 0.7
                    technical.reasons.append("⚠️ EMA200未満のため、テクニカル評価を0.7倍に減衰")

    elif request.trade_style == "day":
        if len(price_df) >= 10:
            ema9_ser = price_df["Close"].ewm(span=9, adjust=False).mean()
            ema20_ser = price_df["Close"].ewm(span=20, adjust=False).mean()
            crossings = sum(
                1
                for i in range(-1, -10, -1)
                if (ema9_ser.iloc[i] > ema20_ser.iloc[i] and ema9_ser.iloc[i - 1] <= ema20_ser.iloc[i - 1])
                or (ema9_ser.iloc[i] < ema20_ser.iloc[i] and ema9_ser.iloc[i - 1] >= ema20_ser.iloc[i - 1])
            )
            if crossings >= 3:
                l3_score *= 0.8
                technical.reasons.append(f"⚠️ 短期レンジ相場（直近クロス{crossings}回）のため、テクニカル評価を0.8倍に減衰")
        if technical.golden_cross and rvol_val >= 1.3 and l6_score >= 20:
            technical.reasons.append("✅ 初動ブレイク検知：EMA9/20クロス＋出来高急増＋先回り検知が連動")

    # 決算発表間近ストッパー (短期・スイングで厳格警戒、長期は警告表示)
    is_near_earnings = False
    earnings_date_str = fund_data.get("next_earnings_date") if fund_data else None
    if earnings_date_str:
        try:
            e_date = datetime.strptime(earnings_date_str, "%Y-%m-%d").date()
            today = datetime.now(timezone.utc).date()
            diff_days = (e_date - today).days
            if 0 <= diff_days <= 5:
                is_near_earnings = True
                if request.trade_style == "long_hold":
                    technical.reasons.append(f"⚠️ 決算発表間近 ({earnings_date_str}) — 長期投資でも発表後の値動き確認を推奨")
                else:
                    stoppers_active.append(f"決算発表間近 ({earnings_date_str})")
        except ValueError:
            pass

    # VIXパニックモード (緊急時は全スタイルで警戒ストッパー)
    if not macro.passed:
        stoppers_active.append(macro.block_reason or "マクロ緊急リスク")

    # === 総合スコア計算 ===
    layers_data = [
        (l6_score, accumulation.max_score if accumulation else 0.0, weights["l6"]),
        (l3_score, technical.max_score, weights["l3"]),
        (fundamental.sub_total, fundamental.max_score, weights["l2"]),
        (qualitative.score, qualitative.max_score, weights["l4"]),
        (income.score if income else 0.0, income.max_score if income else 0.0, weights["l5"]),
    ]

    integrated_total = 0.0
    integrated_max = 0.0
    for s, m, w in layers_data:
        if m > 0 and w > 0:
            integrated_total += float(s) * w
            integrated_max += float(m) * w

    ratio = integrated_total / integrated_max if integrated_max > 0 else 0.0
    normalized_score = round(ratio * 100.0, 1)

    # 総合点の正規化とは別に、スタイル別の全配点に対するデータ充実度を出す。
    expected_layer_max = {
        "l2": 60.0 if request.trade_style == "long_hold" else 40.0 if request.trade_style == "swing" else 0.0,
        "l3": 40.0,
        "l4": 15.0 if request.trade_style == "long_hold" else 40.0 if request.trade_style == "day" else 20.0,
        "l5": 40.0 if request.trade_style == "long_hold" else 0.0,
        "l6": 40.0,
    }
    expected_max = sum(expected_layer_max[key] * weights[key] for key in expected_layer_max)
    data_completeness_pct = (
        round(clamp(integrated_max / expected_max * 100.0, 0.0, 100.0), 1)
        if expected_max > 0 else 0.0
    )

    if ratio >= 0.72:
        final_signal = "Strong Buy"
    elif ratio >= 0.52:
        final_signal = "Buy"
    elif ratio >= 0.32:
        final_signal = "Hold"
    else:
        final_signal = "Sell / Avoid"

    # === スタイル別制約の適用 ===
    # いずれかの制約で Strong Buy が抑制された場合、後段のセクター補正で再び Strong Buy に戻さない
    strong_buy_capped = False
    # 前日比モメンタムは「減衰前の生スコア同士」で比較（バグ修正）
    l3_prev_score = raw_l3_today
    if len(price_df) >= 2:
        l3_prev = analyze_technical(price_df.iloc[:-1], request.trade_style)
        l3_prev_score = l3_prev.score
    score_momentum = round(raw_l3_today - l3_prev_score, 1)

    if request.trade_style == "long_hold":
        # 長期保有では将来性・財務健全性・配当持続性に基づく制約のみ適用
        if fundamental.future_outlook and "慎重" in fundamental.future_outlook:
            strong_buy_capped = True
        if fundamental.future_outlook and "慎重" in fundamental.future_outlook and final_signal == "Strong Buy":
            final_signal = "Buy"
            fundamental.reasons.append("⚠️ 将来性・財務健全性が慎重評価のため Strong Buy を Buy に制限")
        if income and income.dividend_cut_recent:
            strong_buy_capped = True
        if income and income.dividend_cut_recent and final_signal == "Strong Buy":
            final_signal = "Buy"
            income.reasons.append("⚠️ 直近減配傾向があるため Strong Buy を Buy に制限")
        if technical.rsi is not None and technical.rsi >= 75:
            strong_buy_capped = True
            if final_signal == "Strong Buy":
                final_signal = "Buy"
            technical.reasons.append(f"⚠️ RSI高水準({technical.rsi:.0f})のため高値掴み回避として1段階引き下げ")
    else:
        # 短期・スイング向け制約
        if l6_score < 20:
            strong_buy_capped = True
        if l6_score < 20 and final_signal == "Strong Buy":
            final_signal = "Buy"
            technical.reasons.append("⚠️ 先回りスコア不足(20未満)のため上限をBuyに制限")

        if technical.rsi is not None and technical.rsi >= 70:
            strong_buy_capped = True
            if final_signal == "Strong Buy":
                final_signal = "Buy"
            elif final_signal == "Buy":
                final_signal = "Hold"
            technical.reasons.append(f"⚠️ RSI過熱({technical.rsi:.0f})のため判定を1段階引き下げ")

        if score_momentum <= 0:
            strong_buy_capped = True
        if final_signal == "Strong Buy" and score_momentum <= 0:
            final_signal = "Buy"
            technical.reasons.append("⚠️ テクニカル勢いが前日比で増加していないため Strong Buy を制限")

        if score_momentum < 0 and final_signal == "Buy":
            final_signal = "Hold"
            technical.reasons.append("⚠️ テクニカルスコア低下によるピークアウト警戒：Hold 優先")

        l6_prev_score = l6_score
        if len(price_df) >= 2:
            try:
                l6_prev = analyze_accumulation(
                    price_df.iloc[:-1], fund_data, macro, request.trade_style, jp_stock, liquidity_ok
                )
                l6_prev_score = l6_prev.score
            except Exception:
                pass

        if score_momentum < 0 and (l6_score - l6_prev_score) < 0:
            if final_signal in {"Buy", "Hold"}:
                final_signal = "Sell / Avoid"
                technical.reasons.append("❌ テクニカル・先回り検知の両方が低下傾向：Sell 判定を優先")

        if l6_score >= 25 and l3_score < 15 and final_signal in {"Hold", "Sell / Avoid"}:
            final_signal = "Buy"
            if accumulation:
                accumulation.reasons.append("✅ 先回り検知が強力なため「仕込み継続」として Buy 評価")

    # セクター流入・流出補正
    sector_match = None
    sector_name = fund_data.get("sector") if fund_data else None
    industry_name = fund_data.get("industry") if fund_data else None
    if sector_name and (macro.strong_sectors or macro.weak_sectors):
        is_strong = sector_matches(macro.strong_sectors, sector_name, industry_name, jp_stock)
        is_weak = sector_matches(macro.weak_sectors, sector_name, industry_name, jp_stock)
        if is_strong:
            sector_match = True
            if final_signal == "Buy" and not strong_buy_capped:
                final_signal = "Strong Buy"
            elif final_signal == "Hold":
                final_signal = "Buy"
            macro.warnings.append(f"✅ セクター資金流入一致({sector_name})により評価を引き上げ")
        elif is_weak:
            sector_match = False
            if final_signal == "Strong Buy":
                final_signal = "Buy"
            elif final_signal == "Buy":
                final_signal = "Hold"
            macro.warnings.append(f"❌ セクター資金流出({sector_name})により評価を引き下げ")

    # L3/L6 乖離
    l3_l6_divergence = abs(l3_score - l6_score) > 20.0
    if l3_l6_divergence:
        technical.reasons.append("⚠️ テクニカルと先回り検知のスコア乖離が大きいため注意が必要です")

    # ストッパー優先オーバーライド
    if stoppers_active:
        final_signal = "Sell / Watch (ストッパー発動)"
        if accumulation:
            accumulation.stoppers.extend(stoppers_active)

    # 信頼性レーティング
    reliability = "normal"
    if accumulation:
        accumulation.score_momentum = score_momentum
        if len(accumulation.triggered_conditions) >= 5:
            reliability = "high"
        elif not accumulation.is_reliable:
            reliability = "low"

    # === Risk Info & Chart Data & Summary ===
    risk = build_risk_info(
        price_df=price_df,
        fund_data=fund_data,
        trade_style=request.trade_style,
        jp_stock=jp_stock,
        liquidity_ok=liquidity_ok,
        avg_vol=float(avg_vol) if avg_vol is not None and not pd.isna(avg_vol) else None,
        ratio=ratio,
        timeframe=request.timeframe,
        live_price=live_price,
    )
    if live_price is not None:
        technical.current_price = round(live_price, 2)
    chart_data = _build_chart_data(full_df, request.timeframe)
    summary_points = _build_summary_points(
        trade_style=request.trade_style,
        final_signal=final_signal,
        normalized_score=normalized_score,
        macro=macro,
        fundamental=fundamental,
        income=income,
        technical=technical,
        stoppers_active=stoppers_active,
        risk=risk,
    )

    return AnalysisResult(
        symbol=symbol,
        symbol_name=fund_data.get("name") if fund_data else None,
        signal=final_signal,
        trade_style=request.trade_style,
        total_score=round(float(integrated_total), 1) if not pd.isna(integrated_total) else 0.0,
        max_score=round(float(integrated_max), 1) if not pd.isna(integrated_max) else 100.0,
        normalized_score=normalized_score,
        data_completeness_pct=data_completeness_pct,
        analysis_mode=analysis_mode,
        macro=macro,
        fundamental=fundamental,
        technical=technical,
        qualitative=qualitative,
        income=income,
        accumulation=accumulation,
        risk=risk,
        chart_data=chart_data,
        summary_points=summary_points,
        future_outlook_label=fundamental.future_outlook if fundamental else None,
        l3_l6_divergence=l3_l6_divergence,
        is_near_earnings=is_near_earnings,
        sector_flow_match=sector_match,
        reliability_rating=reliability,
        price_is_live=live_price is not None,
        basis_date=basis_date,
        splits=[SplitEvent(date=day, ratio=ratio_) for day, ratio_ in splits_from_series(full_df.get("Stock Splits"))],
    )
