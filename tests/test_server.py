from datetime import date, datetime, timezone

from fastapi.testclient import TestClient

from app.config import Settings
from app.dashboard import DashboardService
from app.models import (
    EvaluationInput,
    OHLC,
    PredictionCreate,
    StockCreate,
)
from app.repository import MemoryRepository, RepositoryError
from app.server import _keepalive_target, create_app
from app.services import StockAnalysisService


class FailingRepository(MemoryRepository):
    def ping(self) -> bool:
        raise RepositoryError("Firestore unavailable")


def test_health_and_mcp_are_public() -> None:
    app = create_app(
        StockAnalysisService(MemoryRepository()),
        Settings(),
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
        assert {
            "add_stock",
            "save_prediction",
            "evaluate_prediction",
            "get_evaluation_history",
            "get_accuracy_report",
        } <= (
            tool_names
        )

def test_firestore_failure_is_reported_without_details() -> None:
    app = create_app(
        StockAnalysisService(FailingRepository()),
        Settings(),
    )
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "DATASTORE_UNAVAILABLE"


def test_mcp_rate_limit_applies_without_authentication() -> None:
    app = create_app(
        StockAnalysisService(MemoryRepository()),
        Settings(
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


def test_dashboard_api_uses_stored_evaluations() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock = service.add_stock(
        StockCreate(
            trading_symbol="SWIGGY",
            company_name="Swiggy Limited",
            exchange="NSE",
            sector="Consumer Services",
        )
    )
    stock_id = stock["stock"]["stock_id"]
    prediction = service.save_prediction(
        PredictionCreate(
            stock_id=stock_id,
            analysis_date=date(2026, 1, 5),
            analysis_timestamp=datetime(
                2026, 1, 5, 3, tzinfo=timezone.utc
            ),
            analysis_session="morning",
            reference_price=100,
            decision="BUY",
            suggested_entry_price=100,
            target_price=120,
            stop_loss=90,
            expected_direction="UP",
            confidence_score=75,
            reasoning="Test prediction",
            prediction_horizon="1 day",
        )
    )
    prediction_id = prediction["prediction"]["prediction_id"]
    service.evaluate_prediction(
        EvaluationInput(
            prediction_id=prediction_id,
            actual_price=120,
            actual_timestamp=datetime(
                2026, 1, 6, 3, tzinfo=timezone.utc
            ),
            market_bars=[
                OHLC(
                    timestamp=datetime(
                        2026, 1, 5, 10, tzinfo=timezone.utc
                    ),
                    open=100,
                    high=120,
                    low=100,
                    close=120,
                    volume=1000,
                )
            ],
            market_calendar_status="TRADING_DAY",
        )
    )

    app = create_app(service, Settings(cors_allowed_origins="https://app.test"))
    with TestClient(app) as client:
        response = client.get(
            "/api/evaluations",
            params={"outcome": "TARGET_HIT"},
            headers={"Origin": "https://app.test"},
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == (
            "https://app.test"
        )
        assert response.json()["evaluations"][0]["outcome"] == "TARGET_HIT"

        summary = client.get("/api/dashboard/summary").json()["summary"]
        assert summary["total_predictions"] == 1
        assert summary["overall_evaluated_predictions"] == 1
        assert summary["successful_targets"] == 1

        detail = client.get(
            f"/api/evaluations/{prediction_id}"
        ).json()
        assert detail["evaluation"]["outcome"] == "TARGET_HIT"

        recent = client.get(
            "/api/dashboard/recent-predictions"
        ).json()["recent_predictions"]
        assert recent[0]["current_price"] == 120
        assert recent[0]["distance_to_target_percentage"] == 0


def test_dashboard_normalises_legacy_evaluation_records() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock = service.add_stock(
        StockCreate(
            trading_symbol="SWIGGY",
            company_name="Swiggy Limited",
            exchange="NSE",
            sector="Consumer Services",
        )
    )
    stock_id = stock["stock"]["stock_id"]
    prediction = service.save_prediction(
        PredictionCreate(
            stock_id=stock_id,
            analysis_date=date(2026, 1, 5),
            analysis_timestamp=datetime(
                2026, 1, 5, 3, tzinfo=timezone.utc
            ),
            analysis_session="morning",
            reference_price=100,
            decision="BUY",
            suggested_entry_price=100,
            target_price=120,
            stop_loss=90,
            expected_direction="UP",
            confidence_score=75,
            reasoning="Legacy test prediction",
            prediction_horizon="1 day",
        )
    )
    prediction_id = prediction["prediction"]["prediction_id"]
    service.repository.save_evaluation(
        {
            "evaluation_id": "legacy-evaluation",
            "prediction_id": prediction_id,
            "stock_id": stock_id,
            "analysis_timestamp": "2026-01-05T03:00:00+00:00",
            "actual_timestamp": "2026-01-06T03:00:00+00:00",
            "actual_price": 120,
            "target_hit": True,
            "stop_loss_hit": False,
            "directional_accuracy": True,
            "prediction_outcome": "CORRECT",
            "hypothetical_trading_return_percentage": 20,
            "data_quality": "intraday_bars",
            "created_at": "2026-01-06T03:00:00+00:00",
        }
    )

    dashboard = DashboardService(service.repository)
    evaluations = dashboard._evaluations()
    assert evaluations[0]["outcome"] == "TARGET_HIT"
    assert evaluations[0]["successful"] is True
    assert evaluations[0]["stock_symbol"] == "SWIGGY"
    assert evaluations[0]["actual_return_percentage"] == 20
    assert evaluations[0]["risk_reward_achieved"] == 2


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
