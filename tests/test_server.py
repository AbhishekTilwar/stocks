from fastapi.testclient import TestClient

from app.config import Settings
from app.repository import MemoryRepository, RepositoryError
from app.server import _keepalive_target, create_app
from app.services import StockAnalysisService


class FailingRepository(MemoryRepository):
    def ping(self) -> bool:
        raise RepositoryError("Firestore unavailable")


def test_health_is_public_and_mcp_requires_api_key() -> None:
    app = create_app(
        StockAnalysisService(MemoryRepository()),
        Settings(mcp_api_key="test-secret", mcp_allowed_hosts="testserver"),
    )
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.headers["X-Request-ID"]

        unauthorized = client.post("/mcp", json={})
        assert unauthorized.status_code == 401

        accepted = client.post(
            "/mcp",
            headers={
                "X-API-Key": "test-secret",
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1"},
                },
            },
        )
        assert accepted.status_code == 200

        tools = client.post(
            "/mcp",
            headers={
                "Authorization": "Bearer test-secret",
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/list",
                "params": {},
            },
        )
        assert tools.status_code == 200
        tool_names = {
            tool["name"] for tool in tools.json()["result"]["tools"]
        }
        assert {"add_stock", "save_prediction", "evaluate_prediction"} <= (
            tool_names
        )

        assert client.get(
            "/.well-known/oauth-authorization-server"
        ).status_code == 404
        assert client.get(
            "/.well-known/oauth-protected-resource/mcp"
        ).status_code == 404


def test_firestore_failure_is_reported_without_details() -> None:
    app = create_app(
        StockAnalysisService(FailingRepository()),
        Settings(mcp_api_key="test-secret", mcp_allowed_hosts="testserver"),
    )
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATASTORE_UNAVAILABLE"


def test_keepalive_target_uses_render_external_url() -> None:
    settings = Settings(
        render_external_url="https://stock-analysis-mcp.onrender.com"
    )
    assert (
        _keepalive_target(settings)
        == "https://stock-analysis-mcp.onrender.com/health"
    )

    override = Settings(
        keepalive_url="https://override.example/health",
        render_external_url="https://stock-analysis-mcp.onrender.com",
    )
    assert _keepalive_target(override) == "https://override.example/health"
