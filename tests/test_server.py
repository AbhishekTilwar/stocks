from fastapi.testclient import TestClient

from app.config import Settings
from app.repository import MemoryRepository, RepositoryError
from app.server import _keepalive_target, create_app
from app.services import StockAnalysisService


class FailingRepository(MemoryRepository):
    def ping(self) -> bool:
        raise RepositoryError("Firestore unavailable")


def test_health_and_mcp_are_public() -> None:
    app = create_app(
        StockAnalysisService(MemoryRepository()),
        Settings(mcp_allowed_hosts="testserver"),
    )
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.headers["X-Request-ID"]

        accepted = client.post(
            "/mcp",
            headers={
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

def test_firestore_failure_is_reported_without_details() -> None:
    app = create_app(
        StockAnalysisService(FailingRepository()),
        Settings(mcp_allowed_hosts="testserver"),
    )
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATASTORE_UNAVAILABLE"


def test_mcp_rate_limit_applies_without_authentication() -> None:
    app = create_app(
        StockAnalysisService(MemoryRepository()),
        Settings(
            mcp_allowed_hosts="testserver",
            rate_limit_per_minute=1,
        ),
    )
    with TestClient(app) as client:
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "1"},
            },
        }
        assert client.post("/mcp", headers=headers, json=payload).status_code == 200
        assert client.post("/mcp", headers=headers, json=payload).status_code == 429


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
