import json


def _save(client, csrf, symbol="7203.T"):
    resp = client.post(
        "/api/history",
        json={
            "symbol": symbol, "trade_style": "swing", "signal": "Buy", "total_score": 60, "max_score": 100,
            "analysis_mode": "基本モード", "result_json": json.dumps({"symbol": symbol}),
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200
    return resp.json()


def test_annotate_history_with_note_and_tags(client, login):
    csrf = login()
    saved = _save(client, csrf)
    assert saved["note"] is None and saved["tags"] == []

    resp = client.patch(
        f"/api/history/{saved['id']}",
        json={"note": "  決算前に打診買い\n様子を見る  ", "tags": ["#決算", "打診", "決算", " "]},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["note"] == "決算前に打診買い\n様子を見る"
    assert body["tags"] == ["決算", "打診"]

    # note だけ更新しても tags は残る
    body = client.patch(f"/api/history/{saved['id']}", json={"note": ""}, headers={"X-CSRF-Token": csrf}).json()
    assert body["note"] is None and body["tags"] == ["決算", "打診"]

    listing = client.get("/api/history").json()
    assert listing[0]["tags"] == ["決算", "打診"]
    detail = client.get(f"/api/history/{saved['id']}").json()
    assert detail["tags"] == ["決算", "打診"]


def test_annotate_validation_and_permissions(client, login):
    csrf = login("alice")
    saved = _save(client, csrf)
    url = f"/api/history/{saved['id']}"
    assert client.patch(url, json={"tags": ["x" * 21]}, headers={"X-CSRF-Token": csrf}).status_code == 422
    assert client.patch(url, json={"tags": [f"t{i}" for i in range(11)]}, headers={"X-CSRF-Token": csrf}).status_code == 422
    assert client.patch(url, json={"note": "a" * 1001}, headers={"X-CSRF-Token": csrf}).status_code == 422
    assert client.patch(url, json={"note": "x"}).status_code == 403  # CSRF なし

    bob_csrf = login("bob")
    assert client.patch(url, json={"note": "x"}, headers={"X-CSRF-Token": bob_csrf}).status_code == 404


def test_filter_by_tag_and_search_note(client, login):
    csrf = login()
    a = _save(client, csrf, "AAPL")
    b = _save(client, csrf, "MSFT")
    client.patch(f"/api/history/{a['id']}", json={"tags": ["決算"], "note": "ガイダンス上方修正"}, headers={"X-CSRF-Token": csrf})
    client.patch(f"/api/history/{b['id']}", json={"tags": ["決算前"]}, headers={"X-CSRF-Token": csrf})

    by_tag = client.get("/api/history", params={"tag": "決算"}).json()
    assert [h["symbol"] for h in by_tag] == ["AAPL"]  # 「決算前」は部分一致させない
    by_tag_hash = client.get("/api/history", params={"tag": "#決算前"}).json()
    assert [h["symbol"] for h in by_tag_hash] == ["MSFT"]
    by_note = client.get("/api/history", params={"symbol": "上方修正"}).json()
    assert [h["symbol"] for h in by_note] == ["AAPL"]
    assert client.get("/api/history", params={"tag": "%"}).json() == []
