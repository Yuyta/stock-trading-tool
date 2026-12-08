from data_fetcher import fetch_macro_data
from models import MacroResult

# USD/JPY の20営業日騰落率に対する閾値 (%)
FX_MILD_MOVE_PCT = 1.5
FX_STRONG_MOVE_PCT = 3.0


def analyze_macro() -> MacroResult:
    data = fetch_macro_data()
    result = MacroResult()

    vix_s = data.get("vix")
    if vix_s is not None and len(vix_s) > 0:
        vix = float(vix_s.iloc[-1])
        result.vix = round(vix, 2)
        if vix > 40:
            result.vix_mode = "emergency"
            result.passed = False
            result.block_reason = f"VIXパニックモード ({vix:.1f} > 40)"
        elif vix > 30:
            result.vix_mode = "caution"
            result.passed = True
            result.block_reason = f"VIX高リスク ({vix:.1f} > 30)"
        elif vix > 25:
            result.vix_mode = "caution"
            result.passed = True
        else:
            result.vix_mode = "normal"
            result.passed = True

    for key, attr in [("wti", "oil_sigma"), ("gold", "gold_sigma")]:
        s = data.get(key)
        if s is not None and len(s) >= 20:
            # 直近20日の平均・標準偏差に対する現在値の乖離（Zスコア）。急騰・急落の両方を検知する。
            window = s.tail(20)
            mean_20d = float(window.mean())
            std_20d = float(window.std())
            current = float(s.iloc[-1])
            sigma = (current - mean_20d) / std_20d if std_20d > 0 else 0.0
            setattr(result, attr, round(sigma, 2))
            if abs(sigma) >= 2.0:
                result.commodity_alert = True

    nk = data.get("nikkei")
    if nk is not None and len(nk) >= 75:
        ma75 = float(nk.rolling(75).mean().iloc[-1])
        result.market_below_ma75 = float(nk.iloc[-1]) < ma75

    us10y = data.get("us10y")
    if us10y is not None and len(us10y) > 0:
        result.us10y = round(float(us10y.iloc[-1]), 3)

    usdjpy = data.get("usdjpy")
    if usdjpy is not None and len(usdjpy) >= 2:
        curr = float(usdjpy.iloc[-1])
        prev = float(usdjpy.iloc[-2])
        if prev > 0:
            result.usdjpy_trend = round((curr / prev - 1.0) * 100.0, 2)
        # 為替影響は単日の振れではなく、約1ヶ月（20営業日）のトレンドで評価する
        if len(usdjpy) >= 21 and float(usdjpy.iloc[-21]) > 0:
            result.usdjpy_change_20d = round((curr / float(usdjpy.iloc[-21]) - 1.0) * 100.0, 2)

    nq = data.get("nasdaq")
    if nq is not None and len(nq) >= 75:
        nq_ma75 = float(nq.rolling(75).mean().iloc[-1])
        result.nasdaq_below_ma75 = float(nq.iloc[-1]) < nq_ma75

    spy = data.get("spy")
    spy_perf = (float(spy.iloc[-1]) / float(spy.iloc[-20]) - 1.0) if spy is not None and len(spy) >= 20 else 0.0
    us_sectors = {"XLK": "xlk", "XLF": "xlf", "XLE": "xle", "XLY": "xly"}

    topix = data.get("topix")
    topix_perf = (float(topix.iloc[-1]) / float(topix.iloc[-20]) - 1.0) if topix is not None and len(topix) >= 20 else 0.0
    jp_sectors = {"銀行": "jp_bank", "商社": "jp_trade", "自動車": "jp_auto", "半導体": "jp_semi"}

    sectors_perf = {}
    for name, k in us_sectors.items():
        sec = data.get(k)
        if sec is not None and len(sec) >= 20:
            sectors_perf[name] = (float(sec.iloc[-1]) / float(sec.iloc[-20]) - 1.0) - spy_perf

    for name, k in jp_sectors.items():
        sec = data.get(k)
        if sec is not None and len(sec) >= 20:
            sectors_perf[name] = (float(sec.iloc[-1]) / float(sec.iloc[-20]) - 1.0) - topix_perf

    if sectors_perf:
        result.strong_sectors = [k for k, outperf in sectors_perf.items() if outperf > 0.02]
        result.weak_sectors = [k for k, outperf in sectors_perf.items() if outperf < -0.02]

    if not result.passed:
        result.warnings.append(f"緊急: {result.block_reason}")
    elif result.vix_mode == "caution":
        result.warnings.append("VIX指数が高いため、新規建玉の縮小を推奨します。")

    if result.market_below_ma75:
        result.warnings.append("主要指数が75日移動平均線を下回っています。")
    if result.commodity_alert:
        result.warnings.append("コモディティ価格（原油・金）の急変が検出されました。")
    if result.usdjpy_change_20d is not None and abs(result.usdjpy_change_20d) >= FX_STRONG_MOVE_PCT:
        direction = "円安" if result.usdjpy_change_20d > 0 else "円高"
        result.warnings.append(
            f"急速な{direction}が進行中です（USD/JPY 20日 {result.usdjpy_change_20d:+.1f}%）。日本株は業種により明暗が分かれます。"
        )

    return result
