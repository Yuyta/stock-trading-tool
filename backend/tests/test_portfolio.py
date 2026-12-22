import json
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pandas as pd

import db_models
from services.portfolio import portfolio_totals, value_holding
from services.price_data import DailyPrices

H = {"id": "x", "symbol": "7203.T", "symbol_name": "Toyota", "quantity": 100, "avg_cost": 2000.0,
     "acquired_on": None, "note": None, "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc)}


def test_value_holding_with_close_and_alerts():
    latest = {"signal": "Sell", "trade_style": "swing", "price": 1900.0, "stop_base": 1850.0,
              "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc)}
    v = value_holding(H, (date(2026, 12, 9), 1800.0), latest)
    assert v["currency"] == "JPY"
    assert v["cost_basis"] == 200000.0 and v["market_value"] == 180000.0
    assert v["unrealized_pl"] == -20000.0 and v["unrealized_pl_pct"] == -10.0
    assert v["price_source"] == "close" and v["price_date"] == date(2026, 12, 9)
    assert v["stop_distance_pct"] < 0
    assert v["alerts"] == ["損切り目安を下回っています", "最新の分析は「見送り・売り」判定です"]


def test_value_holding_falls_back_to_analysis_price_or_none():
    v = value_holding(H, None, {"signal": "Buy", "price": 2200.0, "created_at": None})
    assert v["price_source"] == "analysis" and v["unrealized_pl"] == 20000.0 and v["alerts"] == []
    v = value_holding(H, None, None)
    assert v["current_price"] is None and v["market_value"] is None and v["unrealized_pl"] is None


def test_portfolio_totals_by_currency_ignore_unpriced_lots():
    jp = value_holding(H, (date(2026, 12, 9), 2100.0), None)
    jp_unpriced = value_holding({**H, "id": "y"}, None, None)
    us = value_holding({**H, "id": "z", "symbol": "AAPL", "quantity": 10, "avg_cost": 100.0}, (date(2026, 12, 9), 90.0), None)
    totals = {t["currency"]: t for t in portfolio_totals([jp, jp_unpriced, us])}
    assert totals["JPY"]["cost_basis"] == 400000.0
    assert totals["JPY"]["market_value"] == 210000.0
    assert totals["JPY"]["unrealized_pl"] == 10000.0 and totals["JPY"]["unrealized_pl_pct"] == 5.0
    assert totals["JPY"]["priced_count"] == 1 and totals["JPY"]["holding_count"] == 2
    assert totals["USD"]["unrealized_pl_pct"] == -10.0


def _prices(price, splits=()):
    today = date.today()
    closes = pd.Series([price, price], index=[today - timedelta(days=3), today - timedelta(days=2)], dtype=float)
    return DailyPrices(closes, list(splits))


def test_value_holding_converts_shares_and_stop_after_split():
    """登録後の1:5分割で、評価損益が −80% にならないこと（取得額は変わらない）"""
    latest = {"signal": "Buy", "price": 2100.0, "stop_base": 2000.0, "created_at": datetime(2026, 2, 1, tzinfo=timezone.utc)}
    v = value_holding(H, (date(2026, 12, 9), 420.0), latest, [(date(2026, 4, 1), 5.0)])
    assert v["quantity"] == 500 and v["avg_cost"] == 400.0 and v["split_factor"] == 5.0
    assert v["cost_basis"] == 200000.0 and v["unrealized_pl_pct"] == 5.0
    assert v["stop_base"] == 400.0 and v["alerts"] == []
    # 分割後に株数を入力し直していれば換算しない
    edited = {**H, "basis_at": datetime(2026, 5, 1, tzinfo=timezone.utc)}
    assert value_holding(edited, (date(2026, 12, 9), 420.0), None, [(date(2026, 4, 1), 5.0)])["quantity"] == 100


def test_editing_one_amount_keeps_the_other_on_the_same_basis(client, login, session_factory):
    headers = {"X-CSRF-Token": login()}
    split = [(date.today() - timedelta(days=5), 5.0)]
    with patch("routers.portfolio.get_daily_prices", return_value={"AAPL": _prices(24.0, split)}):
        created = client.post("/api/portfolio/holdings", json={"symbol": "AAPL", "quantity": 10, "avg_cost": 100}, headers=headers).json()
        assert created["quantity"] == 10  # 分割後に登録した株数はそのまま
        db = session_factory()
        db.query(db_models.Holding).update({"basis_at": datetime.now(timezone.utc) - timedelta(days=30)})
        db.commit()
        db.close()
        url = f"/api/portfolio/holdings/{created['id']}"
        assert client.patch(url, json={"note": "メモだけ"}, headers=headers).json()["quantity"] == 50
        updated = client.patch(url, json={"quantity": 60}, headers=headers).json()
        assert updated["quantity"] == 60 and updated["avg_cost"] == 20.0


def test_portfolio_crud(client, login):
    csrf = login()
    headers = {"X-CSRF-Token": csrf}
    with patch("routers.portfolio.get_daily_prices", return_value={"AAPL": _prices(120.0)}):
        resp = client.post("/api/portfolio/holdings", json={"symbol": "aapl", "quantity": 10, "avg_cost": 100}, headers=headers)
        assert resp.status_code == 201, resp.text
        created = resp.json()
        assert created["symbol"] == "AAPL" and created["unrealized_pl"] == 200.0 and created["currency"] == "USD"

        resp = client.patch(f"/api/portfolio/holdings/{created['id']}", json={"quantity": 20, "note": "買い増し"}, headers=headers)
        assert resp.status_code == 200
        assert resp.json()["quantity"] == 20 and resp.json()["note"] == "買い増し" and resp.json()["avg_cost"] == 100

        assert client.patch(f"/api/portfolio/holdings/{created['id']}", json={"quantity": None}, headers=headers).status_code == 422
        assert client.patch(f"/api/portfolio/holdings/{created['id']}", json={"avg_cost": -1}, headers=headers).status_code == 422

        portfolio = client.get("/api/portfolio").json()
        assert len(portfolio["holdings"]) == 1
        assert portfolio["totals"][0]["unrealized_pl"] == 400.0

    assert client.delete(f"/api/portfolio/holdings/{created['id']}", headers=headers).status_code == 200
    with patch("routers.portfolio.get_daily_prices", return_value={}) as mocked:
        assert client.get("/api/portfolio").json() == {"holdings": [], "totals": []}
        mocked.assert_not_called()


def test_portfolio_uses_latest_analysis_for_stop_and_signal(client, login):
    csrf = login()
    headers = {"X-CSRF-Token": csrf}
    result = {"normalized_score": 30, "technical": {"current_price": 95.0}, "risk": {"trailing_stop_base": 98.0}}
    client.post("/api/history", json={
        "symbol": "AAPL", "trade_style": "swing", "signal": "見送り", "total_score": 30, "max_score": 100,
        "analysis_mode": "基本モード", "result_json": json.dumps(result),
    }, headers=headers)
    with patch("routers.portfolio.get_daily_prices", return_value={}):
        client.post("/api/portfolio/holdings", json={"symbol": "AAPL", "quantity": 1, "avg_cost": 100}, headers=headers)
        holding = client.get("/api/portfolio").json()["holdings"][0]
    assert holding["price_source"] == "analysis" and holding["current_price"] == 95.0
    assert holding["latest_signal"] == "見送り" and holding["stop_base"] == 98.0
    assert len(holding["alerts"]) == 2


def test_portfolio_is_private_limited_and_deleted_with_user(client, login, session_factory):
    from routers.portfolio import MAX_HOLDINGS

    csrf = login("alice")
    with patch("routers.portfolio.get_daily_prices", return_value={}):
        created = client.post("/api/portfolio/holdings", json={"symbol": "AAPL", "quantity": 1, "avg_cost": 1}, headers={"X-CSRF-Token": csrf}).json()
        assert client.post("/api/portfolio/holdings", json={"symbol": "AAPL", "quantity": 1, "avg_cost": 1}).status_code == 403

        bob = login("bob")
        assert client.get("/api/portfolio").json()["holdings"] == []
        assert client.delete(f"/api/portfolio/holdings/{created['id']}", headers={"X-CSRF-Token": bob}).status_code == 404
        for _ in range(MAX_HOLDINGS):
            client.post("/api/portfolio/holdings", json={"symbol": "MSFT", "quantity": 1, "avg_cost": 1}, headers={"X-CSRF-Token": bob})
        assert client.post("/api/portfolio/holdings", json={"symbol": "MSFT", "quantity": 1, "avg_cost": 1}, headers={"X-CSRF-Token": bob}).status_code == 400
        assert client.delete("/api/user", headers={"X-CSRF-Token": bob}).status_code == 200

    db = session_factory()
    assert db.query(db_models.Holding).count() == 1  # alice の分だけ残る
    db.close()
