import base64
import hashlib

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.repository import MemoryRepository, RepositoryError
from app.oauth import OAuthConfigurationError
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


def test_oauth_requires_a_client_secret() -> None:
    with pytest.raises(OAuthConfigurationError, match="client credentials"):
        create_app(
            StockAnalysisService(MemoryRepository()),
            Settings(
                mcp_allowed_hosts="testserver",
                render_external_url="https://testserver",
            ),
        )


def test_oauth_metadata_and_pkce_flow() -> None:
    app = create_app(
        StockAnalysisService(MemoryRepository()),
        Settings(
            mcp_api_key="test-secret",
            mcp_allowed_hosts="testserver",
            render_external_url="https://testserver",
            oauth_client_id="chatgpt-mcp",
            oauth_allowed_redirect_uri=(
                "https://chatgpt.com/connector/oauth/callback"
            ),
        ),
    )
    with TestClient(app, follow_redirects=False) as client:
        authorization_server = client.get(
            "/.well-known/oauth-authorization-server"
        )
        assert authorization_server.status_code == 200
        metadata = authorization_server.json()
        assert metadata["authorization_endpoint"] == (
            "https://testserver/authorize"
        )
        assert metadata["token_endpoint"] == "https://testserver/token"
        assert "registration_endpoint" not in metadata

        protected_resource = client.get(
            "/.well-known/oauth-protected-resource/mcp"
        )
        assert protected_resource.status_code == 200
        assert protected_resource.json()["resource"] == (
            "https://testserver/mcp"
        )

        unauthorized = client.post(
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
                    "clientInfo": {"name": "chatgpt", "version": "1"},
                },
            },
        )
        assert unauthorized.status_code == 401

        verifier = "a" * 43
        challenge = (
            base64.urlsafe_b64encode(
                hashlib.sha256(verifier.encode()).digest()
            )
            .decode()
            .rstrip("=")
        )
        authorization = client.get(
            "/authorize",
            params={
                "client_id": "chatgpt-mcp",
                "redirect_uri": (
                    "https://chatgpt.com/connector/oauth/callback"
                ),
                "response_type": "code",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "scope": "mcp",
                "state": "test-state",
                "resource": "https://testserver/mcp",
            },
        )
        assert authorization.status_code == 302
        location = authorization.headers["location"]
        assert "state=test-state" in location
        code = location.split("code=", 1)[1].split("&", 1)[0]

        token = client.post(
            "/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": (
                    "https://chatgpt.com/connector/oauth/callback"
                ),
                "client_id": "chatgpt-mcp",
                "client_secret": "test-secret",
                "code_verifier": verifier,
                "resource": "https://testserver/mcp",
            },
        )
        assert token.status_code == 200
        access_token = token.json()["access_token"]

        initialize = client.post(
            "/mcp",
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {access_token}",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "chatgpt", "version": "1"},
                },
            },
        )
        assert initialize.status_code == 200
        assert initialize.json()["result"]["serverInfo"]["name"] == (
            "Stock Analysis MCP"
        )

        tools = client.post(
            "/mcp",
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {access_token}",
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

        api_key_initialize = client.post(
            "/mcp",
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
                "X-API-Key": "test-secret",
            },
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "api-key-client", "version": "1"},
                },
            },
        )
        assert api_key_initialize.status_code == 200
