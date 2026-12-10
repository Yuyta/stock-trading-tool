import json
from datetime import date, datetime, timedelta, timezone

import pandas as pd
from unittest.mock import patch

import db_models
from services.performance import classify_signal, compute_performance, dedupe_daily, evaluate_returns


def _closes(start: date, prices):
    """start から営業日（平日）ごとに prices を並べた終値シリーズ。"""
    days = []
    d = start
    while len(days) < len(prices):
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return pd.Series(prices, index=days, dtype=float)


AS_OF = datetime(2026, 3, 1, tzinfo=timezone.utc)


def test_classify_signal():
    assert classify_signal("Strong Buy") == "strong_buy"
    assert classify_signal("Buy (押し目)") == "buy"
    assert classify_signal("Hold") == "hold"
    assert classify_signal("Sell") == "avoid"
    assert classify_signal("見送り") == "avoid"


def test_evaluate_returns_uses_trading_day_offsets_and_marks_pending():
    closes = _closes(date(2026, 1, 5), [100, 101, 102, 103, 104, 110])  # 1/5(月)〜1/12(月)
    # 2026-01-05 15:00 JST（=06:00 UTC）に分析。基準日は 1/5
    created = datetime(2026, 1, 5, 6, 0, tzinfo=timezone.utc)
    result = evaluate_returns(
        symbol="7203.T", created_at=created, analysis_price=100.0, closes=closes, horizons=[1, 5, 20], as_of=AS_OF,
    )
    assert result["base_price"] == 100.0
    assert result["returns"] == {1: 1.0, 5: 10.0, 20: None}


def test_evaluate_returns_ignores_today_unconfirmed_close():
    closes = _closes(date(2026, 1, 5), [100, 120])
    created = datetime(2026, 1, 5, 6, 0, tzinfo=timezone.utc)
    as_of = datetime(2026, 1, 6, 3, 0, tzinfo=timezone.utc)  # 1/6 12:00 JST（取引時間中）
    result = evaluate_returns(
        symbol="7203.T", created_at=created, analysis_price=None, closes=closes, horizons=[1], as_of=as_of,
    )
    assert result["returns"] == {1: None}


def test_evaluate_returns_uses_new_york_date_for_us_symbols():
    closes = _closes(date(2026, 1, 5), [100, 105, 110])
    # 1/6 03:00 UTC は NY では 1/5 夜 → 基準日は 1/5
    created = datetime(2026, 1, 6, 3, 0, tzinfo=timezone.utc)
    result = evaluate_returns(
        symbol="AAPL", created_at=created, analysis_price=None, closes=closes, horizons=[1], as_of=AS_OF,
    )
    assert result["returns"] == {1: 5.0}


def test_dedupe_daily_keeps_latest_analysis_per_symbol_and_day():
    rows = [
        {"id": 1, "symbol": "AAPL", "signal": "Hold", "created_at": datetime(2026, 1, 5, 15, tzinfo=timezone.utc)},
        {"id": 2, "symbol": "AAPL", "signal": "Buy", "created_at": datetime(2026, 1, 5, 18, tzinfo=timezone.utc)},
        {"id": 3, "symbol": "AAPL", "signal": "Buy", "created_at": datetime(2026, 1, 6, 18, tzinfo=timezone.utc)},
    ]
    assert [r["id"] for r in dedupe_daily(rows)] == [3, 2]


def test_compute_performance_aggregates_by_signal_group():
    closes = {
        "AAA": _closes(date(2026, 1, 5), [100, 110, 120]),
        "BBB": _closes(date(2026, 1, 5), [100, 90, 80]),
    }
    t = datetime(2026, 1, 5, 18, tzinfo=timezone.utc)
    rows = [
        {"id": "a", "symbol": "AAA", "signal": "Buy", "created_at": t, "metrics": {"price": 100}},
        {"id": "b", "symbol": "BBB", "signal": "Buy", "created_at": t, "metrics": {"price": 100}},
        {"id": "c", "symbol": "CCC", "signal": "Sell", "created_at": t, "metrics": {}},
    ]
    closes["CCC"] = _closes(date(2026, 1, 5), [50, 45, 40])
    result = compute_performance(rows, closes, [1, 2], as_of=AS_OF)
    groups = {g["group"]: g for g in result["groups"]}

    buy_h1 = groups["buy"]["results"][0]
    assert groups["buy"]["count"] == 2
    assert buy_h1["evaluated"] == 2 and buy_h1["win_rate"] == 50.0 and buy_h1["avg_return"] == 0.0
    avoid_h2 = groups["avoid"]["results"][1]
    assert avoid_h2["win_rate"] == 100.0 and avoid_h2["avg_return"] == -20.0
    assert groups["hold"]["results"][0]["win_rate"] is None
    assert len(result["items"]) == 3


def test_compute_performance_reports_missing_symbols_and_extra_groups():
    t = datetime(2026, 1, 5, 18, tzinfo=timezone.utc)
    rows = [
        {"id": "a", "symbol": "AAA", "signal": "Hold", "created_at": t, "metrics": {"price": 100, "my": True}},
        {"id": "b", "symbol": "ZZZ", "signal": "Buy", "created_at": t, "metrics": {}},
    ]
    closes = {"AAA": _closes(date(2026, 1, 5), [100, 103])}
    result = compute_performance(
        rows, closes, [1], as_of=AS_OF, extra_groups={"mine": lambda r: bool(r["metrics"].get("my"))},
    )
    assert result["missing_symbols"] == ["ZZZ"]
    mine = result["extra_groups"]["mine"]
    assert mine["count"] == 1
    assert mine["results"][0]["win_rate"] == 100.0 and mine["results"][0]["avg_return"] == 3.0


def _add_history(db, user_id, symbol, signal, created_at, price):
    metrics = {"v": 1, "price": price, "score_pct": 60, "layers": {}, "acc_conditions": []}
    db.add(db_models.AnalysisHistory(
        user_id=user_id, symbol=symbol, symbol_name=symbol, trade_style="swing", signal=signal,
        total_score=60, max_score=100, analysis_mode="基本モード",
        result_json=json.dumps({"symbol": symbol}), metrics_json=json.dumps(metrics), created_at=created_at,
    ))


def test_performance_endpoint(client, login, session_factory):
    login("alice")
    db = session_factory()
    user = db.query(db_models.User).filter_by(username="alice").one()
    created = datetime(2026, 1, 5, 18, tzinfo=timezone.utc)
    _add_history(db, user.id, "AAPL", "Buy", created, 100.0)
    _add_history(db, user.id, "MSFT", "Sell", created, 200.0)
    db.commit()
    db.close()

    closes = {
        "AAPL": _closes(date(2026, 1, 5), [100] + [101] * 25),
        "MSFT": _closes(date(2026, 1, 5), [200] + [190] * 25),
    }
    with patch("routers.insights.get_daily_closes", return_value=closes) as mocked:
        resp = client.get("/api/insights/performance", params={"trade_style": "swing"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert mocked.call_args.args[0] == {"AAPL", "MSFT"}
    assert body["horizons"] == [5, 20]
    assert body["analyzed_count"] == 2 and body["truncated"] is False
    groups = {g["group"]: g for g in body["groups"]}
    assert groups["buy"]["results"][1]["win_rate"] == 100.0
    assert groups["avoid"]["results"][0]["avg_return"] == -5.0
    assert {item["symbol"] for item in body["items"]} == {"AAPL", "MSFT"}


def test_performance_endpoint_requires_login_and_scopes_to_user(client, login, session_factory):
    client.cookies.clear()
    assert client.get("/api/insights/performance").status_code == 401

    login("alice")
    db = session_factory()
    alice = db.query(db_models.User).filter_by(username="alice").one()
    _add_history(db, alice.id, "AAPL", "Buy", datetime(2026, 1, 5, tzinfo=timezone.utc), 100.0)
    db.commit()
    db.close()

    login("bob")
    with patch("routers.insights.get_daily_closes", return_value={}) as mocked:
        body = client.get("/api/insights/performance").json()
    assert body["analyzed_count"] == 0
    mocked.assert_not_called()
