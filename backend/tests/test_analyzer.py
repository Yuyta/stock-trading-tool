from datetime import datetime, timedelta
from unittest.mock import patch
import pandas as pd

from data_fetcher import _analyze_dividend_history, _normalize_dividend_yield_pct
from models import AnalyzeRequest
from services.analysis.engine import analyze


def test_analyze_swing_success(mock_price_df, mock_fundamental_data, mock_macro_data):
    """スイングトレードモードの正常系テスト"""
    request = AnalyzeRequest(symbol="AAPL", trade_style="swing", timeframe="1d")

    with patch("services.analysis.engine.fetch_price_history", return_value=mock_price_df), \
         patch("services.analysis.engine.analyze_macro", return_value=mock_macro_data), \
         patch("services.analysis.engine.fetch_fundamentals", return_value=mock_fundamental_data), \
         patch("services.analysis.engine.is_jp_stock", return_value=False):

        result = analyze(request)

        assert result.symbol == "AAPL"
        assert result.trade_style == "swing"
        assert result.signal in ["Strong Buy", "Buy", "Hold", "Sell / Avoid", "Watch", "Sell / Watch (ストッパー発動)"]
        assert result.total_score >= 0
        assert result.normalized_score is not None
        assert len(result.chart_data) > 0
        assert result.chart_data[0].volume is not None
        assert result.technical is not None
        assert result.fundamental is not None
        assert len(result.summary_points) >= 1


def test_analyze_day_success(mock_price_df, mock_macro_data):
    """デイトレモードの正常系テスト（ファンダ除外・マクロ補正も付かない）"""
    request = AnalyzeRequest(symbol="7203", trade_style="day", timeframe="5m")
    mock_fund = {"name": "Toyota", "market_cap": 30_000_000_000_000}

    with patch("services.analysis.engine.fetch_price_history", return_value=mock_price_df), \
         patch("services.analysis.engine.analyze_macro", return_value=mock_macro_data), \
         patch("services.analysis.engine.fetch_fundamentals", return_value=mock_fund), \
         patch("services.analysis.engine.is_jp_stock", return_value=True):

        result = analyze(request)

        assert result.trade_style == "day"
        assert result.analysis_mode == "デイトレモード"
        assert result.fundamental.sub_total == 0
        assert result.fundamental.max_score == 0
        assert not any("マクロ影響" in r for r in result.fundamental.reasons)


def test_analyze_invalid_symbol(mock_macro_data):
    """無効な銘柄コードの場合の異常系テスト"""
    request = AnalyzeRequest(symbol="INVALID", trade_style="swing")

    with patch("services.analysis.engine.analyze_macro", return_value=mock_macro_data), \
         patch("services.analysis.engine.fetch_price_history", return_value=None):
        result = analyze(request)

        assert "のデータを取得できませんでした" in result.error
        assert result.signal == "見送り"


def test_analyze_vix_emergency(mock_price_df, mock_fundamental_data, mock_macro_data):
    """VIX緊急事態（マクロNG）の場合にストッパーが発動すること"""
    request = AnalyzeRequest(symbol="AAPL", trade_style="swing")
    mock_macro_data.vix = 45.0
    mock_macro_data.vix_mode = "emergency"
    mock_macro_data.passed = False
    mock_macro_data.block_reason = "VIXパニックモード (45.0 > 40)"

    with patch("services.analysis.engine.fetch_price_history", return_value=mock_price_df), \
         patch("services.analysis.engine.analyze_macro", return_value=mock_macro_data), \
         patch("services.analysis.engine.fetch_fundamentals", return_value=mock_fundamental_data):

        result = analyze(request)
        assert result.macro.vix_mode == "emergency"
        assert result.macro.passed is False
        assert "ストッパー" in result.signal


def test_long_hold_evaluates_future_prospects_and_dividend_sustainability(mock_price_df, mock_macro_data):
    """長期保有モードで財務健全性・将来成長性・配当持続性が評価されること"""
    request = AnalyzeRequest(symbol="9432.T", trade_style="long_hold", timeframe="1d")
    strong_future_fund = {
        "name": "NTT",
        "per": 11.5,
        "trailing_per": 13.0,
        "forward_per": 11.2,
        "pbr": 1.1,
        "roe": 14.0,
        "op_income_growth_avg": 12.0,
        "revenue_growth": 11.0,
        "operating_margin": 16.5,
        "earnings_growth": 14.0,
        "debt_to_equity": 40.0,
        "current_ratio": 1.8,
        "free_cash_flow": 500_000_000_000,
        "operating_cash_flow": 800_000_000_000,
        "dividend_yield": 3.8,
        "five_year_avg_yield": 3.1,
        "payout_ratio": 42.0,
        "fcf_dividend_coverage": 2.1,
        "dividend_streak_years": 5,
        "dividend_cut_recent": False,
        "market_cap": 10_000_000_000_000,
        "sector": "Communication Services",
        "news_headlines": ["増配を発表", "過去最高益を更新"],
        "next_earnings_date": (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d"),
    }

    with patch("services.analysis.engine.fetch_price_history", return_value=mock_price_df), \
         patch("services.analysis.engine.analyze_macro", return_value=mock_macro_data), \
         patch("services.analysis.engine.fetch_fundamentals", return_value=strong_future_fund), \
         patch("services.analysis.engine.is_jp_stock", return_value=True):

        result = analyze(request)
        assert result.trade_style == "long_hold"
        assert result.fundamental.future_score > 12.0
        assert result.fundamental.future_outlook == "有望・財務健全"
        assert result.future_outlook_label == "有望・財務健全"
        assert result.income is not None
        assert result.income.fcf_dividend_coverage == 2.1
        assert result.income.dividend_streak_years == 5
        assert result.signal in ["Strong Buy", "Buy"]


def test_long_hold_restricts_strong_buy_on_dividend_cut_and_weak_future(mock_price_df, mock_macro_data):
    """長期保有で減配傾向や将来性・財務の慎重評価時にStrong Buyが制限されること"""
    request = AnalyzeRequest(symbol="7203.T", trade_style="long_hold", timeframe="1d")
    weak_fund = {
        "name": "Weak Corp",
        "per": 11.0,
        "trailing_per": 10.0,
        "forward_per": 14.0,
        "pbr": 0.9,
        "roe": 11.0,
        "op_income_growth_avg": 5.0,
        "revenue_growth": -8.0,
        "operating_margin": 2.0,
        "earnings_growth": -15.0,
        "debt_to_equity": 250.0,
        "current_ratio": 0.85,
        "free_cash_flow": -100_000_000,
        "operating_cash_flow": -50_000_000,
        "dividend_yield": 4.5,
        "five_year_avg_yield": 3.0,
        "payout_ratio": 85.0,
        "fcf_dividend_coverage": 0.4,
        "dividend_streak_years": 0,
        "dividend_cut_recent": True,
        "market_cap": 100_000_000_000,
        "sector": "Consumer Cyclical",
        "news_headlines": ["上方修正", "増益"],
        "next_earnings_date": (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d"),
    }

    with patch("services.analysis.engine.fetch_price_history", return_value=mock_price_df), \
         patch("services.analysis.engine.analyze_macro", return_value=mock_macro_data), \
         patch("services.analysis.engine.fetch_fundamentals", return_value=weak_fund), \
         patch("services.analysis.engine.is_jp_stock", return_value=True):

        result = analyze(request)
        assert result.fundamental.future_outlook == "慎重（成長・財務に課題）"
        assert result.signal != "Strong Buy"


def test_dividend_yield_unit_normalization():
    """yfinanceのパーセント値・小数混在が正しく%に正規化されること"""
    assert _normalize_dividend_yield_pct(2.88, 0.02878) == 2.88
    assert _normalize_dividend_yield_pct(0.0288, 0.0288) == 2.88
    assert _normalize_dividend_yield_pct(0.31, 0.00305) == 0.31
    assert _normalize_dividend_yield_pct(None, 0.035) == 3.5


def test_dividend_history_analysis_excludes_incomplete_year():
    """年の途中の配当データで誤って減配判定されないこと"""
    dates = pd.to_datetime([
        "2023-03-28", "2023-09-28",
        "2024-03-28", "2024-09-28",
        "2025-03-28", "2025-09-28",
        "2026-03-28",  # 2026年はまだ年1回しか払っていない途中年
    ])
    divs = pd.Series([40.0, 40.0, 45.0, 45.0, 50.0, 50.0, 52.0], index=dates)
    streak, cut_recent = _analyze_dividend_history(divs)
    assert cut_recent is False
    assert streak == 2


def test_jquants_prefers_fy_statements_over_quarterly():
    """J-Quants取得時に四半期と通期(FY)が混在してもFYのみで成長率を計算すること"""
    from unittest.mock import MagicMock
    from data_fetcher import _fetch_jquants

    token_resp = MagicMock(status_code=200)
    token_resp.json.return_value = {"idToken": "dummy-id-token"}

    stmts_resp = MagicMock(status_code=200)
    stmts_resp.json.return_value = {
        "statements": [
            {"DisclosedDate": "2024-05-10", "TypeOfDocument": "FYFinancialStatements_Consolidated_JP", "OperatingProfit": "100"},
            {"DisclosedDate": "2024-08-10", "TypeOfDocument": "1QFinancialStatements_Consolidated_JP", "OperatingProfit": "25"},
            {"DisclosedDate": "2025-05-10", "TypeOfDocument": "FYFinancialStatements_Consolidated_JP", "OperatingProfit": "120"},
        ]
    }

    with patch("data_fetcher.requests.post", return_value=token_resp), \
         patch("data_fetcher.requests.get", return_value=stmts_resp):
        res = _fetch_jquants("7203.T", "dummy-refresh")
        # FY(100 -> 120) の +20% のみが算出され、1Q(25) の混在で異常値にならないこと
        assert res["op_income_growth_avg"] == 20.0


def test_accumulation_penalty_applied_before_integration(mock_price_df, mock_macro_data):
    """L6信頼性減点（項目数<3）が総合スコア計算前に反映されること"""
    from services.analysis.accumulation import analyze_accumulation

    acc = analyze_accumulation(
        price_df=mock_price_df,
        fund_data={"per": 12.0, "sector": "Other"},
        macro=mock_macro_data,
        trade_style="swing",
        jp_stock=False,
        liquidity_ok=True,
    )
    if not acc.stopped and len(acc.triggered_conditions) < 3:
        assert acc.is_reliable is False


def test_sector_matching_maps_macro_labels_to_yfinance_sectors():
    """マクロのセクターラベル(ETF名/日本語業種)が yfinance の sector/industry と照合されること"""
    from services.analysis.utils import sector_matches

    assert sector_matches(["XLK"], "Technology", "Consumer Electronics", jp_stock=False)
    assert sector_matches(["銀行"], "Financial Services", "Banks - Regional", jp_stock=True)
    assert sector_matches(["半導体"], "Technology", "Semiconductor Equipment & Materials", jp_stock=True)
    # 日本株には米国ETFラベルを、米国株には日本の業種ラベルを適用しない
    assert not sector_matches(["XLF"], "Financial Services", "Banks - Regional", jp_stock=True)
    assert not sector_matches(["銀行"], "Financial Services", "Banks - Diversified", jp_stock=False)
    assert not sector_matches(["XLE"], None, None, jp_stock=False)


def test_jp_symbol_detection_supports_alphanumeric_codes():
    """東証の英字入り新コード（例: 130A）も日本株として扱い .T に正規化すること"""
    from data_fetcher import is_jp_stock, normalize_jp_symbol

    assert is_jp_stock("7203") and is_jp_stock("7203.T") and is_jp_stock("130A")
    assert not is_jp_stock("AAPL") and not is_jp_stock("NVDA")
    assert normalize_jp_symbol("7203") == "7203.T"
    assert normalize_jp_symbol("7203.JP") == "7203.T"
    assert normalize_jp_symbol("130a") == "130A.T"
    assert normalize_jp_symbol("AAPL") == "AAPL"


def test_technical_ema200_is_none_when_history_is_short(mock_price_df):
    """200本未満のデータでは EMA200 を EMA75 で代用せず None を返すこと"""
    from services.analysis.technical import analyze_technical

    short = analyze_technical(mock_price_df.tail(120), "swing")
    assert short.ema200 is None
    assert short.ema75 is not None

    full = analyze_technical(mock_price_df, "swing")
    assert full.ema200 is not None


def test_wilder_rsi_bounds_and_direction():
    """RSI が 0〜100 に収まり、上昇一辺倒では高く・下落一辺倒では低くなること"""
    from services.analysis.utils import wilder_rsi

    up = wilder_rsi(pd.Series([float(i) for i in range(1, 60)]))
    down = wilder_rsi(pd.Series([float(i) for i in range(60, 1, -1)]))
    assert 95 <= up.iloc[-1] <= 100
    assert 0 <= down.iloc[-1] <= 5


def test_news_count_24h_parses_iso_and_rfc822_dates():
    """yfinance新形式(ISO8601)とRSS(RFC822)の公開日時から24時間以内の件数を数えること"""
    from email.utils import format_datetime
    from datetime import timezone
    from data_fetcher import _count_recent, _parse_epoch

    now = datetime.now(timezone.utc)
    stamps = [
        _parse_epoch((now - timedelta(hours=2)).isoformat()),
        _parse_epoch(format_datetime(now - timedelta(hours=5))),
        _parse_epoch((now - timedelta(days=3)).isoformat()),
        _parse_epoch("not a date"),
        _parse_epoch(None),
    ]
    assert _count_recent(stamps) == 2


def test_commodity_alert_detects_sharp_drop():
    """原油・金の急落（-2σ）も急変として検知されること"""
    from services.analysis.macro import analyze_macro

    oil = pd.Series([80.0 + (i % 2) * 0.5 for i in range(30)] + [70.0])
    with patch("services.analysis.macro.fetch_macro_data", return_value={"wti": oil}):
        macro = analyze_macro()
    assert macro.oil_sigma is not None and macro.oil_sigma <= -2.0
    assert macro.commodity_alert is True


def test_fx_adjustment_reflects_yen_direction_and_sector():
    """円安・円高の方向と業種（輸出型 / 輸入・内需型 / 中立）に応じて為替補正の符号が変わること"""
    from services.analysis.engine import _fx_adjustment

    exporter = ("Consumer Cyclical", "Auto Manufacturers")
    importer = ("Utilities", "Utilities - Regulated Electric")
    neutral = ("Financial Services", "Banks - Regional")

    # 急速な円安 (+3%以上)
    assert _fx_adjustment(3.5, *exporter)[0] == 5.0
    assert _fx_adjustment(3.5, *importer)[0] == -5.0
    # 緩やかな円高 (-1.5%〜-3%)
    assert _fx_adjustment(-2.0, *exporter)[0] == -2.5
    assert _fx_adjustment(-2.0, *importer)[0] == 2.5
    # 中立業種は補正なしだが参考理由を表示
    delta, reason = _fx_adjustment(-4.0, *neutral)
    assert delta == 0.0 and reason is not None and "円高" in reason
    # 小幅な変動・データなしは補正も表示もしない
    assert _fx_adjustment(1.0, *exporter) == (0.0, None)
    assert _fx_adjustment(None, *exporter) == (0.0, None)


def test_fx_adjustment_applied_to_jp_exporter_on_strong_yen(mock_price_df, mock_macro_data):
    """円高局面では日本の輸出型銘柄のファンダスコアが減点されること（円安時の加点のみではない）"""
    request = AnalyzeRequest(symbol="7203.T", trade_style="swing", timeframe="1d")
    fund = {
        "name": "Toyota",
        "per": 10.0,
        "pbr": 0.9,
        "roe": 12.0,
        "op_income_growth_avg": 8.0,
        "sector": "Consumer Cyclical",
        "industry": "Auto Manufacturers",
        "news_headlines": [],
    }

    def run(change_20d):
        macro = mock_macro_data.model_copy(update={"usdjpy_change_20d": change_20d})
        with patch("services.analysis.engine.fetch_price_history", return_value=mock_price_df), \
             patch("services.analysis.engine.analyze_macro", return_value=macro), \
             patch("services.analysis.engine.fetch_fundamentals", return_value=dict(fund)), \
             patch("services.analysis.engine.is_jp_stock", return_value=True):
            return analyze(request).fundamental

    neutral_fx = run(0.0)
    strong_yen = run(-4.0)
    weak_yen = run(4.0)
    assert strong_yen.sub_total < neutral_fx.sub_total
    assert any("円高" in r and "逆風" in r for r in strong_yen.reasons)
    assert weak_yen.sub_total >= neutral_fx.sub_total
    assert any("円安" in r and "追い風" in r for r in weak_yen.reasons)


def test_macro_computes_20d_usdjpy_change():
    """USD/JPY の20営業日騰落率が算出され、急変時に警告が出ること"""
    from services.analysis.macro import analyze_macro

    usdjpy = pd.Series([150.0] * 21 + [145.0])  # 20営業日前 150 → 145 (約 -3.3%: 円高)
    with patch("services.analysis.macro.fetch_macro_data", return_value={"usdjpy": usdjpy}):
        macro = analyze_macro()
    assert macro.usdjpy_change_20d == round((145.0 / 150.0 - 1.0) * 100.0, 2)
    assert any("円高" in w for w in macro.warnings)
