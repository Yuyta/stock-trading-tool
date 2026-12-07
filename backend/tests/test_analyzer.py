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

\n