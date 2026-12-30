from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from database import get_db
from main import app
from rate_limiter import rate_limiter

client = TestClient(app)


def test_health_check():
    """ヘルスチェックエンドポイントのテスト"""
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def _override_db(db):
    return patch.dict(app.dependency_overrides, {get_db: lambda: db})


def test_db_health_check_queries_database():
    """DB ヘルスチェックは実際に DB へクエリを発行する"""
    rate_limiter.reset()
    db = MagicMock()
    with _override_db(db):
        response = client.get("/api/health/db")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    db.execute.assert_called_once()


def test_db_health_check_returns_503_when_database_is_down():
    """DB に接続できない場合は 503 を返し、接続情報を応答に含めない"""
    rate_limiter.reset()
    db = MagicMock()
    db.execute.side_effect = OperationalError("SELECT 1", {}, Exception("host=secret.example.com"))
    with _override_db(db):
        response = client.get("/api/health/db")
    assert response.status_code == 503
    assert "secret.example.com" not in response.text


def test_db_health_check_is_rate_limited():
    """公開エンドポイントのため、IP 単位で回数を制限する"""
    rate_limiter.reset()
    with _override_db(MagicMock()):
        codes = [client.get("/api/health/db").status_code for _ in range(11)]
    rate_limiter.reset()
    assert codes == [200] * 10 + [429]


def test_analyze_endpoint_success():
    """分析エンドポイントの正常系テスト（ロジックはモック）"""
    mock_result = {
        "symbol": "AAPL",
        "signal": "Buy",
        "trade_style": "swing",
        "total_score": 65.0,
        "max_score": 100.0,
        "normalized_score": 65.0,
        "analysis_mode": "標準モード",
        "macro": {"vix": 20.0, "passed": True},
        "chart_data": [],
        "reliability_rating": "normal",
        "summary_points": ["テスト要約"],
    }

    with patch("routers.analysis.analyze", return_value=mock_result):
        response = client.post(
            "/api/analyze",
            json={"symbol": "AAPL", "trade_style": "swing", "timeframe": "1d"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["symbol"] == "AAPL"
        assert data["signal"] == "Buy"


def test_search_endpoint_success():
    """銘柄検索エンドポイントの正常系テスト"""
    with patch("yfinance.Search") as mock_search:
        mock_instance = mock_search.return_value
        mock_instance.quotes = [
            {"symbol": "7203.T", "shortname": "Toyota Motor", "exchange": "TYO", "quoteType": "EQUITY"}
        ]

        response = client.get("/api/search?q=7203")

        assert response.status_code == 200
        data = response.json()
        assert len(data["results"]) >= 1
        assert data["results"][0]["symbol"] == "7203.T"


def test_unhandled_error_returns_json_with_cors_headers():
    """想定外の例外でも JSON の 500 応答に CORS ヘッダが付き、フロントで内容を表示できること"""
    from config import ALLOWED_ORIGINS

    origin = ALLOWED_ORIGINS[0] if ALLOWED_ORIGINS else "http://localhost:5173"
    safe_client = TestClient(app, raise_server_exceptions=False)
    with patch("routers.analysis.analyze", side_effect=RuntimeError("boom")):
        response = safe_client.post(
            "/api/analyze",
            json={"symbol": "AAPL", "trade_style": "swing", "timeframe": "1d"},
            headers={"Origin": origin},
        )
    assert response.status_code == 500
    assert response.json() == {"detail": "サーバー内部でエラーが発生しました"}
    assert response.headers.get("access-control-allow-origin") == origin
    assert response.headers.get("x-content-type-options") == "nosniff"


def test_cors_preflight_allows_every_method_the_frontend_uses():
    """フロントは別オリジンから PUT（設定保存）・PATCH・DELETE も送るので、プリフライトで許可されること"""
    from config import ALLOWED_ORIGINS

    origin = ALLOWED_ORIGINS[0] if ALLOWED_ORIGINS else "http://localhost:5173"
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        response = TestClient(app).options(
            "/api/preferences",
            headers={"Origin": origin, "Access-Control-Request-Method": method,
                     "Access-Control-Request-Headers": "content-type,x-csrf-token"},
        )
        assert response.status_code == 200, method
        assert method in response.headers.get("access-control-allow-methods", ""), method
