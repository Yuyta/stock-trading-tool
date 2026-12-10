import json
import time
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import StaticPool

import db_models
from database import ensure_schema_compatibility
from services.history_metrics import backfill_history_metrics, build_comparison, extract_metrics


def _login(client: TestClient, username: str = "alice") -> str:
    client.cookies.clear()
    assert client.post("/api/signup", json={"username": username, "password": "Password123"}).status_code == 201
    assert client.post("/api/login", json={"username": username, "password": "Password123"}).status_code == 200
    return client.cookies.get("csrf_token")


def _result(signal: str, score: float, price: float, rsi: float, conditions, technical_score: float = 20.0):
    return {
        "symbol": "7203.T",
        "signal": signal,
        "trade_style": "swing",
        "total_score": score,
        "max_score": 100,
        "normalized_score": score,
        "technical": {"score": technical_score, "max_score": 40, "current_price": price, "rsi": rsi},
        "fundamental": {"sub_total": 30, "max_score": 50},
        "accumulation": {"score": 10, "max_score": 40, "triggered_conditions": conditions},
        "macro": {"passed": True},
        "chart_data": [{"time": "2026-01-01", "price": price}] * 50,
    }


def _save(client: TestClient, csrf: str, result: dict, trade_style: str = "swing"):
    resp = client.post(
        "/api/history",
        json={
            "symbol": result["symbol"],
            "symbol_name": "Toyota",
            "trade_style": trade_style,
            "signal": result["signal"],
            "total_score": result["total_score"],
            "max_score": result["max_score"],
            "analysis_mode": "基本モード",
            "result_json": json.dumps(result),
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200, resp.text
    time.sleep(0.02)  # Windows の時計分解能（約15ms）で作成日時が同値にならないようにする
    return resp.json()


def test_save_returns_comparison_with_previous_analysis(client: TestClient):
    csrf = _login(client)

    first = _save(client, csrf, _result("Hold", 50, 2000, 45, ["BBスクイーズ"], technical_score=15))
    assert first["comparison"] is None
    assert "result_json" not in first

    second = _save(client, csrf, _result("Buy", 62.5, 2100, 58, ["出来高増加"], technical_score=25))
    comp = second["comparison"]
    assert comp["previous_id"] == first["id"]
    assert comp["previous_signal"] == "Hold"
    assert comp["current_signal"] == "Buy"
    assert comp["signal_changed"] is True
    assert comp["score_delta"] == 12.5
    assert comp["price_change_pct"] == 5.0
    assert comp["previous_rsi"] == 45 and comp["current_rsi"] == 58
    assert comp["new_conditions"] == ["出来高増加"]
    assert comp["lost_conditions"] == ["BBスクイーズ"]
    technical = next(layer for layer in comp["layers"] if layer["key"] == "technical")
    assert technical["delta"] == 10 and technical["max_score"] == 40


def test_comparison_is_scoped_to_same_trade_style(client: TestClient):
    csrf = _login(client)
    _save(client, csrf, _result("Hold", 50, 2000, 45, []), trade_style="long_hold")
    saved = _save(client, csrf, _result("Buy", 60, 2100, 50, []), trade_style="swing")
    assert saved["comparison"] is None


def test_list_omits_result_json_and_detail_includes_it(client: TestClient):
    csrf = _login(client)
    first = _save(client, csrf, _result("Hold", 50, 2000, 45, []))
    second = _save(client, csrf, _result("Buy", 60, 2100, 50, []))

    listing = client.get("/api/history")
    assert listing.status_code == 200
    items = listing.json()
    assert [item["id"] for item in items] == [second["id"], first["id"]]
    assert all("result_json" not in item for item in items)

    detail = client.get(f"/api/history/{second['id']}")
    assert detail.status_code == 200
    body = detail.json()
    assert json.loads(body["result_json"])["signal"] == "Buy"
    assert body["comparison"]["previous_id"] == first["id"]

    oldest = client.get(f"/api/history/{first['id']}").json()
    assert oldest["comparison"] is None


def test_timeline_returns_points_in_chronological_order(client: TestClient):
    csrf = _login(client)
    _save(client, csrf, _result("Hold", 50, 2000, 45, []))
    _save(client, csrf, _result("Buy", 60, 2100, 50, []))
    _save(client, csrf, _result("Strong Buy", 70, 2200, 55, []), trade_style="long_hold")

    resp = client.get("/api/history/timeline", params={"symbol": "7203.t", "trade_style": "swing"})
    assert resp.status_code == 200
    points = resp.json()
    assert [p["signal"] for p in points] == ["Hold", "Buy"]
    assert [p["score_pct"] for p in points] == [50, 60]
    assert [p["price"] for p in points] == [2000, 2100]

    all_styles = client.get("/api/history/timeline", params={"symbol": "7203.T"}).json()
    assert len(all_styles) == 3


def test_other_users_cannot_read_history_detail_or_timeline(client: TestClient):
    csrf = _login(client, "alice")
    saved = _save(client, csrf, _result("Buy", 60, 2100, 50, []))

    _login(client, "bob")
    assert client.get(f"/api/history/{saved['id']}").status_code == 404
    assert client.get("/api/history/timeline", params={"symbol": "7203.T"}).json() == []


def test_history_endpoints_require_login(client: TestClient):
    client.cookies.clear()
    assert client.get("/api/history").status_code == 401
    assert client.get("/api/history/timeline", params={"symbol": "7203.T"}).status_code == 401
    assert client.get(f"/api/history/{uuid.uuid4()}").status_code == 401


def test_extract_metrics_ignores_malformed_values():
    metrics = extract_metrics({
        "normalized_score": "90",
        "total_score": 30,
        "max_score": 60,
        "technical": {"current_price": float("nan"), "rsi": True, "score": 10, "max_score": 40},
        "accumulation": {"triggered_conditions": ["x" * 500, 3, "", "ok"]},
        "fundamental": "not-a-dict",
        "macro": {"passed": "yes"},
    })
    assert metrics["score_pct"] == 50.0
    assert metrics["price"] is None
    assert metrics["rsi"] is None
    assert metrics["layers"] == {"technical": [10, 40]}
    assert metrics["acc_conditions"] == ["x" * 100, "ok"]
    assert metrics["macro_passed"] is None


def test_build_comparison_handles_missing_previous_metrics():
    comp = build_comparison(
        previous_id="p",
        previous_created_at="t",
        previous_signal="Buy",
        current_signal="Buy",
        previous_metrics={},
        current_metrics={"price": 100, "score_pct": 60, "layers": {"technical": [10, 40]}},
    )
    assert comp["signal_changed"] is False
    assert comp["score_delta"] is None
    assert comp["price_change_pct"] is None
    assert comp["layers"][0]["previous"] is None and comp["layers"][0]["current"] == 10


def test_backfill_fills_missing_metrics(session_factory):
    db = session_factory()
    user = db_models.User(username="carol", hashed_password="x")
    db.add(user)
    db.commit()
    for idx in range(3):
        db.add(db_models.AnalysisHistory(
            user_id=user.id,
            symbol="AAPL",
            trade_style="swing",
            signal="Buy",
            total_score=60,
            max_score=100,
            analysis_mode="基本モード",
            result_json=json.dumps(_result("Buy", 60 + idx, 100 + idx, 50, [])) if idx else "not json",
        ))
    db.commit()

    assert backfill_history_metrics(db, batch_size=2) == 3
    assert backfill_history_metrics(db) == 0
    prices = sorted(
        (json.loads(row.metrics_json)["price"] is not None)
        for row in db.query(db_models.AnalysisHistory).all()
    )
    assert prices == [False, True, True]
    db.close()


def test_backfill_upgrades_outdated_metrics_version(session_factory):
    """旧バージョン（v1: stop_base なし）の metrics は起動時に1回だけ作り直す"""
    from services.history_metrics import METRICS_VERSION

    db = session_factory()
    user = db_models.User(username="dave", hashed_password="x")
    db.add(user)
    db.commit()
    result = {**_result("Buy", 60, 100, 50, []), "risk": {"trailing_stop_base": 93.0}}
    db.add(db_models.AnalysisHistory(
        user_id=user.id, symbol="AAPL", trade_style="swing", signal="Buy", total_score=60, max_score=100,
        analysis_mode="基本モード", result_json=json.dumps(result),
        metrics_json=json.dumps({"v": 1, "price": 100.0}, separators=(",", ":")),
    ))
    db.commit()

    assert backfill_history_metrics(db) == 1
    assert backfill_history_metrics(db) == 0
    metrics = json.loads(db.query(db_models.AnalysisHistory).one().metrics_json)
    assert metrics["v"] == METRICS_VERSION and metrics["stop_base"] == 93.0
    db.close()


def test_schema_compatibility_adds_metrics_column_to_existing_table():
    engine = create_engine("sqlite:///:memory:", poolclass=StaticPool)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE analysis_histories (id CHAR(32) PRIMARY KEY, result_json VARCHAR)"))
    ensure_schema_compatibility(engine)
    columns = {col["name"] for col in inspect(engine).get_columns("analysis_histories")}
    assert "metrics_json" in columns
    ensure_schema_compatibility(engine)  # 2回目は何もしない


def test_naive_timestamps_are_serialized_as_utc(client: TestClient):
    csrf = _login(client)
    saved = _save(client, csrf, _result("Buy", 60, 2100, 50, []))
    listing = client.get("/api/history").json()
    timeline = client.get("/api/history/timeline", params={"symbol": "7203.T"}).json()
    for value in (saved["created_at"], listing[0]["created_at"], timeline[0]["created_at"]):
        assert value.endswith("Z") or value.endswith("+00:00")
