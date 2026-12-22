import json
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pandas as pd

import db_models
from services.price_data import DailyPrices
from services.preferences import my_score


def test_my_score_weights_and_missing_layers():
    layers = {"fundamental": [40, 50], "technical": [10, 40], "income": [0, 0]}
    assert my_score(layers, {"fundamental": 1, "technical": 1, "income": 1}) == 55.6  # 50/90
    assert my_score(layers, {"fundamental": 0, "technical": 1}) == 25.0
    assert my_score(layers, {"fundamental": 2, "technical": 1}) == 64.3  # (80+10)/(100+40)
    assert my_score({}, {"fundamental": 1}) is None
    assert my_score(None, {"fundamental": 1}) is None
    assert my_score({"fundamental": [99, 50]}, {"fundamental": 1}) == 100.0  # 満点を超えない


def test_preferences_defaults_and_update(client, login):
    csrf = login()
    defaults = client.get("/api/preferences").json()
    assert defaults["my_score_enabled"] is False and defaults["buy_threshold"] == 60
    assert defaults["layer_weights"]["technical"] == 1

    body = {"default_trade_style": "day", "my_score_enabled": True, "buy_threshold": 55,
            "layer_weights": {"fundamental": 2, "technical": 1, "qualitative": 0, "income": 0, "accumulation": 1.5}}
    assert client.put("/api/preferences", json=body).status_code == 403  # CSRF なし
    resp = client.put("/api/preferences", json=body, headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 200
    assert client.get("/api/preferences").json() == resp.json()

    bad = {**body, "layer_weights": {k: 0 for k in body["layer_weights"]}}
    assert client.put("/api/preferences", json=bad, headers={"X-CSRF-Token": csrf}).status_code == 422
    assert client.put("/api/preferences", json={**body, "buy_threshold": 101}, headers={"X-CSRF-Token": csrf}).status_code == 422
    assert client.put("/api/preferences", json={**body, "layer_weights": {"technical": 5}}, headers={"X-CSRF-Token": csrf}).status_code == 422

    login("bob")
    assert client.get("/api/preferences").json()["my_score_enabled"] is False


def test_performance_includes_my_score_group(client, login, session_factory):
    csrf = login()
    client.put("/api/preferences", json={"my_score_enabled": True, "buy_threshold": 60,
               "layer_weights": {"fundamental": 1, "technical": 1, "qualitative": 1, "income": 1, "accumulation": 1}},
               headers={"X-CSRF-Token": csrf})
    db = session_factory()
    user = db.query(db_models.User).filter_by(username="alice").one()
    created = datetime(2026, 1, 5, 18, tzinfo=timezone.utc)
    for symbol, layers in [("AAA", {"technical": [35, 40]}), ("BBB", {"technical": [10, 40]})]:
        metrics = {"v": 2, "price": 100.0, "layers": layers}
        db.add(db_models.AnalysisHistory(
            user_id=user.id, symbol=symbol, trade_style="swing", signal="Hold", total_score=50, max_score=100,
            analysis_mode="基本モード", result_json="{}", metrics_json=json.dumps(metrics), created_at=created,
        ))
    db.commit()
    db.close()

    days = [date(2026, 1, 5) + timedelta(days=i) for i in range(40)]
    days = [d for d in days if d.weekday() < 5]
    closes = pd.Series([100.0] + [110.0] * (len(days) - 1), index=days)
    prices = {s: DailyPrices(closes) for s in ("AAA", "BBB")}
    with patch("routers.insights.get_daily_prices", return_value=prices):
        body = client.get("/api/insights/performance", params={"trade_style": "swing"}).json()
    assert body["my_score"]["threshold"] == 60
    assert body["my_score"]["count"] == 1  # AAA (87.5) のみ
    assert body["my_score"]["results"][0]["win_rate"] == 100.0


def test_preferences_removed_with_user(client, login, session_factory):
    csrf = login()
    client.put("/api/preferences", json={"my_score_enabled": True}, headers={"X-CSRF-Token": csrf})
    assert client.delete("/api/user", headers={"X-CSRF-Token": csrf}).status_code == 200
    db = session_factory()
    assert db.query(db_models.UserPreference).count() == 0
    db.close()
