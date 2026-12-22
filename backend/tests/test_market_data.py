"""J-Quants V2・未確定の足・株式分割・予想レンジのテスト。"""

import json
import math
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from data_fetcher import _fetch_jquants, _merge_jquants
from models import AnalyzeRequest
from services.analysis.bars import split_live_bar
from services.analysis.engine import analyze
from services.analysis.risk import build_risk_info
from services.analysis.volatility import annual_volatility, expected_ranges, stop_width
from services.history_metrics import build_comparison, extract_metrics
from services.splits import adjust_price, clean_splits, split_factor, splits_from_series


# ===== J-Quants V2 =====

def _fy(year, disclosed, **values):
    return {
        "DiscDate": disclosed, "DiscTime": "15:30:00", "DocType": "FYFinancialStatements_Consolidated_IFRS",
        "CurFYSt": f"{year - 1}-04-01", "CurFYEn": f"{year}-03-31", **values,
    }


def _response(data, status=200, **extra):
    resp = MagicMock(status_code=status)
    resp.json.return_value = {"data": data, **extra}
    return resp


def test_jquants_v2_uses_api_key_header_and_latest_correction():
    data = [
        _fy(2025, "2025-05-08", OP="120", EPS="50", BPS="500"),
        _fy(2024, "2024-05-08", OP="100", EPS="40", BPS="450"),
        _fy(2025, "2025-06-01", OP="150", EPS="60", BPS="500"),  # 訂正開示
        # 業績予想の修正は実績が空欄。通期の実績として扱わない
        {"DiscDate": "2025-10-01", "DocType": "EarnForecastRevision", "CurPerType": "FY", "OP": "", "FOP": "999",
         "CurFYSt": "2025-04-01", "CurFYEn": "2026-03-31"},
    ]
    with patch("data_fetcher.requests.get", return_value=_response(data)) as get:
        res = _fetch_jquants("7203.T", "key-123")
    assert get.call_args.args[0] == "https://api.jquants.com/v2/fins/summary"
    assert get.call_args.kwargs["headers"] == {"x-api-key": "key-123"}
    assert get.call_args.kwargs["params"] == {"code": "7203"}
    assert res["_jq_status"] == "ok" and res["_jq_fy_end"] == "2025-03-31"
    assert res["roe"] == pytest.approx(12.0) and res["op_income_growth_avg"] == pytest.approx(50.0)


def test_jquants_follows_pagination_and_skips_irregular_years():
    irregular = {**_fy(2025, "2025-05-08", OP="90"), "CurFYEn": "2024-12-31"}  # 決算期変更で9か月決算
    pages = [_response([_fy(2024, "2024-05-08", OP="100", NP="10", Eq="100")], pagination_key="next"), _response([irregular])]
    with patch("data_fetcher.requests.get", side_effect=pages) as get:
        res = _fetch_jquants("7203.T", "key")
    assert get.call_count == 2 and get.call_args.kwargs["params"]["pagination_key"] == "next"
    assert "op_income_growth_avg" not in res


@pytest.mark.parametrize("status,expected", [(403, "invalid_key"), (429, "rate_limited"), (500, "error")])
def test_jquants_reports_why_it_failed(status, expected):
    with patch("data_fetcher.requests.get", return_value=_response([], status)):
        assert _fetch_jquants("7203.T", "key") == {"_jq_status": expected}


def test_jquants_rejects_non_ascii_key_without_request():
    with patch("data_fetcher.requests.get") as get:
        assert _fetch_jquants("7203.T", "キー") == {"_jq_status": "invalid_key"}
    get.assert_not_called()


def test_merge_prefers_recent_reports_only():
    yf = {"roe": 9.0, "op_income_growth_avg": 5.0, "per": 12.0}
    recent = (date.today() - timedelta(days=200)).isoformat()
    old = (date.today() - timedelta(days=700)).isoformat()
    jq = {"_jq_status": "ok", "roe": 11.0, "op_income_growth_avg": 30.0}

    merged = _merge_jquants(yf, {**jq, "_jq_fy_end": recent, "_jq_growth_years": 3})
    assert (merged["roe"], merged["op_income_growth_avg"], merged["per"], merged["_jq_used"]) == (11.0, 30.0, 12.0, True)
    # 1年分だけの成長率では、複数年の平均を置き換えない
    assert _merge_jquants(yf, {**jq, "_jq_fy_end": recent, "_jq_growth_years": 1})["op_income_growth_avg"] == 5.0
    stale = _merge_jquants(yf, {**jq, "_jq_fy_end": old, "_jq_growth_years": 3})
    assert stale["roe"] == 9.0 and stale["_jq_used"] is False
    # 欠けている値は古くても補う
    assert _merge_jquants({"roe": None}, {**jq, "_jq_fy_end": old})["roe"] == 11.0


# ===== 株式分割 =====

def test_split_helpers():
    series = pd.Series([0.0, 5.0, 0.0], index=pd.DatetimeIndex(["2026-01-05", "2026-01-06", "2026-01-07"], tz="Asia/Tokyo"))
    splits = splits_from_series(series)
    assert splits == [(date(2026, 1, 6), 5.0)]
    assert split_factor(splits, date(2026, 1, 5)) == 5.0 and split_factor(splits, date(2026, 1, 6)) == 1.0
    assert splits_from_series(None) == []
    # 併合（10株→1株）
    assert adjust_price(100.0, 0.1, 1010.0) == pytest.approx(1000.0)
    # 不正な値は捨てる
    assert clean_splits([("bad", 2), ("2026-01-01", "x"), ("2026-01-01", 0), ("2026-01-01", float("nan")), 5]) == []


def test_comparison_and_metrics_keep_split_basis():
    result = {
        "technical": {"current_price": 210.0}, "splits": [{"date": "2026-04-01", "ratio": 5.0}],
        "risk": {"expected_ranges": [{"horizon_days": 20, "low": 190.0, "high": 230.0}, {"horizon_days": "x"}, None]},
    }
    current = json.loads(json.dumps(extract_metrics(result)))
    assert current["splits"] == [["2026-04-01", 5.0]] and current["ranges"] == {"20": [190.0, 230.0]}

    comparison = build_comparison(
        previous_id="p", previous_created_at=datetime(2026, 3, 1, tzinfo=timezone.utc), previous_signal="Hold",
        current_signal="Buy", previous_metrics={"price": 1000.0}, current_metrics=current, symbol="7203.T",
    )
    assert comparison["previous_price"] == 200.0 and comparison["price_change_pct"] == 5.0
    assert comparison["split_adjusted"] is True
    assert "splits" not in extract_metrics({"technical": {"current_price": 1.0}})


def test_timeline_prices_share_one_basis(client, login):
    headers = {"X-CSRF-Token": login()}

    def save(price, **extra):
        body = {"normalized_score": 50, "technical": {"current_price": price}, **extra}
        client.post("/api/history", json={
            "symbol": "7203.T", "trade_style": "swing", "signal": "Hold", "total_score": 50, "max_score": 100,
            "analysis_mode": "基本モード", "result_json": json.dumps(body),
        }, headers=headers)

    save(1000.0)
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=2)).date().isoformat()
    save(205.0, splits=[{"date": tomorrow, "ratio": 5.0}])
    points = client.get("/api/history/timeline", params={"symbol": "7203.T"}).json()
    assert points[0]["price"] == 200.0


# ===== 未確定の足 =====

def _bars(index, closes, volumes=None):
    closes = np.asarray(closes, dtype=float)
    return pd.DataFrame({
        "Open": closes, "High": closes * 1.005, "Low": closes * 0.995, "Close": closes,
        "Volume": volumes if volumes is not None else [1_000_000] * len(closes),
    }, index=index)


@pytest.mark.parametrize("symbol,tz,now,live", [
    ("7203.T", "Asia/Tokyo", "2026-12-22 10:00", True),
    ("7203.T", "Asia/Tokyo", "2026-12-22 15:45", True),   # 大引け直後は配信遅延のため未確定
    ("7203.T", "Asia/Tokyo", "2026-12-22 16:00", False),
    ("7203.T", "Asia/Tokyo", "2026-12-23 08:00", False),
    ("AAPL", "America/New_York", "2026-12-22 12:00", True),
    ("AAPL", "America/New_York", "2026-12-22 16:30", False),
])
def test_daily_bar_is_confirmed_after_the_close(symbol, tz, now, live):
    df = _bars(pd.DatetimeIndex(["2026-12-21", "2026-12-22"], tz=tz), [100, 103])
    confirmed, price = split_live_bar(df, symbol, "1d", now=pd.Timestamp(now, tz=tz))
    assert (len(confirmed), price) == ((1, 103.0) if live else (2, None))


def test_weekly_monthly_and_intraday_bars():
    tz = "Asia/Tokyo"

    def is_live(index, timeframe, now):
        df = _bars(pd.DatetimeIndex(index, tz=tz), [100, 101])
        return split_live_bar(df, "7203.T", timeframe, now=pd.Timestamp(now, tz=tz))[1] is not None

    week = ["2026-12-07", "2026-12-14"]
    assert is_live(week, "1wk", "2026-12-18 12:00") and not is_live(week, "1wk", "2026-12-18 16:00")
    month = ["2026-10-01", "2026-11-01"]
    assert is_live(month, "1mo", "2026-11-30 20:00") and not is_live(month, "1mo", "2026-12-01 00:00")
    five = ["2026-12-22 10:00", "2026-12-22 10:05"]
    assert is_live(five, "5m", "2026-12-22 10:20") and not is_live(five, "5m", "2026-12-22 10:30")


def _analyze(price_df, macro, symbol="7203.T"):
    with patch("services.analysis.engine.fetch_price_history", return_value=price_df), \
         patch("services.analysis.engine.fetch_fundamentals", return_value={}), \
         patch("services.analysis.engine.analyze_macro", return_value=macro.model_copy(deep=True)):
        return analyze(AnalyzeRequest(symbol=symbol, trade_style="swing", timeframe="1d"))


def _history(days=260, seed=1):
    rng = np.random.default_rng(seed)
    today = pd.Timestamp.now(tz="Asia/Tokyo").normalize()
    index = pd.date_range(end=today + pd.offsets.Day(3), periods=days, freq="D")  # 最後の足は必ず未確定
    return _bars(index, 1000 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, days))), list(rng.integers(900_000, 1_100_000, days)))


def test_signal_does_not_depend_on_time_of_day(mock_macro_data):
    """取引時間中でも、出来高が途中までの今日の足に判定が左右されないこと"""
    df = _history()
    after_close = _analyze(df.iloc[:-1].set_axis(df.index[:-1] - pd.offsets.Day(4)), mock_macro_data)
    live = df.copy()
    live.iloc[-1, live.columns.get_loc("Volume")] = 1_000
    live.iloc[-1, live.columns.get_loc("Close")] = float(df["Close"].iloc[-2]) * 1.01
    during = _analyze(live, mock_macro_data)

    assert during.price_is_live and not after_close.price_is_live
    assert during.basis_date == df.index[-2].strftime("%Y-%m-%d")
    assert (during.signal, during.normalized_score) == (after_close.signal, after_close.normalized_score)
    assert during.technical.volume_ratio == after_close.technical.volume_ratio
    assert during.technical.current_price == pytest.approx(live["Close"].iloc[-1], abs=0.01)
    assert during.chart_data[-1].price == during.technical.current_price


def test_intraday_crash_still_triggers_stopper(mock_macro_data):
    df = _history()
    df.iloc[-1, df.columns.get_loc("Close")] = float(df["Close"].iloc[-2]) * 0.92
    result = _analyze(df, mock_macro_data)
    assert any("直近の急変 (-8.0%)" in s for s in result.accumulation.stoppers)


# ===== 予想レンジと損切り幅 =====

def test_range_and_stop_widen_with_volatility():
    calm, wild = expected_ranges(1000.0, 0.15, [5, 20]), expected_ranges(1000.0, 0.50, [5, 20])
    assert [r.horizon_days for r in calm] == [5, 20]
    assert calm[0].high < calm[1].high < wild[1].high and wild[1].low < calm[1].low < 1000.0
    assert math.sqrt(calm[1].low * calm[1].high) == pytest.approx(1000.0, abs=0.1)  # 方向は予想しない
    assert stop_width("swing", 0.15) == pytest.approx(0.049, abs=0.001)
    assert stop_width("swing", 0.50) == pytest.approx(0.101, abs=0.001)
    assert expected_ranges(1000.0, 0.2, [1, 3]) == []


def test_range_covers_about_80_percent_of_simulated_paths():
    rng = np.random.default_rng(7)
    hits = []
    for _ in range(400):
        path = 100 * np.exp(np.cumsum(rng.normal(0, 0.27 / math.sqrt(252), 81)))
        vol = annual_volatility(pd.Series(path[:61]))
        r = expected_ranges(path[60], vol, [20])[0]
        hits.append(r.low <= path[80] <= r.high)
    assert 0.74 <= np.mean(hits) <= 0.90


def _risk(df, style="swing", **kwargs):
    return build_risk_info(
        price_df=df, fund_data=kwargs.pop("fund_data", None), trade_style=style, jp_stock=True,
        liquidity_ok=True, avg_vol=1.0, ratio=0.5, **kwargs,
    )


def test_risk_info_falls_back_to_fixed_stops():
    df = _history(260)
    daily = _risk(df)
    assert daily.stop_is_volatility_based and len(daily.expected_ranges) == 2
    assert daily.trailing_stop_base < float(df["Close"].iloc[-1])

    for fixed in (_risk(df, timeframe="1wk"), _risk(df.tail(40))):
        assert not fixed.stop_is_volatility_based and fixed.expected_ranges == []
        assert fixed.trailing_stop_base_label == "損切り目安 (−7%)" and fixed.trailing_stop_high_label == "高値から −10%"
    long_fixed = _risk(df.tail(40), "long_hold")
    assert long_fixed.trailing_stop_base_label == "警戒ライン (−10%)" and long_fixed.trailing_stop_high_label == "撤退検討 (−15%)"
    assert _risk(df, "day").expected_ranges == []


def test_risk_warns_when_earnings_fall_inside_the_range():
    soon = (datetime.now(timezone.utc) + timedelta(days=10)).date().isoformat()
    later = (datetime.now(timezone.utc) + timedelta(days=60)).date().isoformat()
    df = _history(260)
    assert any(soon in w for w in _risk(df, fund_data={"next_earnings_date": soon}).warnings)
    assert not any("決算発表" in w for w in _risk(df, fund_data={"next_earnings_date": later}).warnings)
