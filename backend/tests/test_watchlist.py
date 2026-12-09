import json
import time

import db_models
from routers.watchlist import MAX_WATCHLIST_ITEMS


def _post(client, csrf, symbol, name=None):
    return client.post("/api/watchlist", json={"symbol": symbol, "symbol_name": name}, headers={"X-CSRF-Token": csrf})


def test_watchlist_crud_and_validation(client, login):
    csrf = login("alice")
    resp = _post(client, csrf, " 7203.t ", "トヨタ")
    assert resp.status_code == 201
    item = resp.json()
    assert item["symbol"] == "7203.T" and item["latest"] == []

    assert _post(client, csrf, "7203.T").status_code == 409
    assert _post(client, csrf, "bad symbol!").status_code == 422
    assert client.post("/api/watchlist", json={"symbol": "AAPL"}).status_code == 403  # CSRF なし

    listing = client.get("/api/watchlist").json()
    assert [i["symbol"] for i in listing] == ["7203.T"]

    assert client.delete(f"/api/watchlist/{item['id']}", headers={"X-CSRF-Token": csrf}).status_code == 200
    assert client.get("/api/watchlist").json() == []


def test_watchlist_limit(client, login):
    csrf = login("alice")
    for i in range(MAX_WATCHLIST_ITEMS):
        assert _post(client, csrf, f"S{i}").status_code == 201
    resp = _post(client, csrf, "ONEMORE")
    assert resp.status_code == 400
    assert str(MAX_WATCHLIST_ITEMS) in resp.json()["detail"]


def test_watchlist_includes_latest_analysis_per_style(client, login, session_factory):
    csrf = login("alice")
    for style, signal, score in [("swing", "Hold", 50), ("swing", "Buy", 65), ("long_hold", "Hold", 40)]:
        result = {
            "normalized_score": score,
            "technical": {"current_price": 2000 + score},
            "risk": {"trailing_stop_base": 1900},
        }
        resp = client.post(
            "/api/history",
            json={
                "symbol": "7203.T", "trade_style": style, "signal": signal, "total_score": score,
                "max_score": 100, "analysis_mode": "基本モード", "result_json": json.dumps(result),
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code == 200
        time.sleep(0.02)  # Windows の時計分解能（約15ms）で作成日時が同値にならないようにする
    _post(client, csrf, "7203.T")

    item = client.get("/api/watchlist").json()[0]
    latest = {entry["trade_style"]: entry for entry in item["latest"]}
    assert set(latest) == {"swing", "long_hold"}
    assert latest["swing"]["signal"] == "Buy" and latest["swing"]["score_pct"] == 65
    assert latest["swing"]["price"] == 2065


def test_watchlist_is_private_and_removed_with_user(client, login, session_factory):
    csrf = login("alice")
    item = _post(client, csrf, "AAPL").json()

    bob_csrf = login("bob")
    assert client.get("/api/watchlist").json() == []
    assert client.delete(f"/api/watchlist/{item['id']}", headers={"X-CSRF-Token": bob_csrf}).status_code == 404

    alice_csrf = None
    client.cookies.clear()
    assert client.post("/api/login", json={"username": "alice", "password": "Password123"}).status_code == 200
    alice_csrf = client.cookies.get("csrf_token")
    assert client.delete("/api/user", headers={"X-CSRF-Token": alice_csrf}).status_code == 200

    db = session_factory()
    assert db.query(db_models.WatchlistItem).count() == 0
    db.close()
