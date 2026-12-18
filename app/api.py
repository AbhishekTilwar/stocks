from __future__ import annotations

from datetime import datetime, timezone

from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.config import Settings
from app.dashboard import DashboardService
from app.kite_mcp import KiteMcpClient, KiteMcpError
from app.models import EvaluationFilterInput, SnapshotCreate, StockReference
from app.services import StockAnalysisService, StockNotFound


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "success": False,
            "error": {"code": code, "message": message},
        },
    )


def _filters(request: Request) -> EvaluationFilterInput:
    params = request.query_params
    values = {
        key: params.get(key)
        for key in (
            "stock",
            "date_from",
            "date_to",
            "outcome",
            "prediction_horizon",
            "decision",
            "limit",
            "cursor",
        )
        if params.get(key) is not None
    }
    return EvaluationFilterInput.model_validate(values)


def register_api_routes(
    mcp: FastMCP,
    service: StockAnalysisService,
    settings: Settings | None = None,
) -> None:
    dashboard = DashboardService(service.repository)
    active_settings = settings or Settings()

    @mcp.custom_route("/api/evaluations", methods=["GET"], name="api-evaluations")
    async def evaluations(request: Request) -> JSONResponse:
        try:
            filters = _filters(request)
        except ValidationError as exc:
            return _error(422, "INVALID_QUERY", exc.errors()[0]["msg"])
        return JSONResponse(dashboard.list_evaluations(filters))

    @mcp.custom_route(
        "/api/evaluations/{prediction_id}",
        methods=["GET"],
        name="api-evaluation-detail",
    )
    async def evaluation_detail(request: Request) -> JSONResponse:
        result = dashboard.get_evaluation(
            request.path_params["prediction_id"]
        )
        if not result["success"]:
            return _error(
                404,
                result["error"]["code"],
                result["error"]["message"],
            )
        return JSONResponse(result)

    @mcp.custom_route(
        "/api/dashboard/summary",
        methods=["GET"],
        name="api-dashboard-summary",
    )
    async def dashboard_summary(request: Request) -> JSONResponse:
        return JSONResponse(dashboard.summary())

    @mcp.custom_route(
        "/api/dashboard/accuracy",
        methods=["GET"],
        name="api-dashboard-accuracy",
    )
    async def dashboard_accuracy(request: Request) -> JSONResponse:
        return JSONResponse(dashboard.accuracy())

    @mcp.custom_route(
        "/api/dashboard/stock-performance",
        methods=["GET"],
        name="api-dashboard-stock-performance",
    )
    async def dashboard_stock_performance(
        request: Request,
    ) -> JSONResponse:
        return JSONResponse(dashboard.stock_performance())

    @mcp.custom_route(
        "/api/dashboard/horizon-performance",
        methods=["GET"],
        name="api-dashboard-horizon-performance",
    )
    async def dashboard_horizon_performance(
        request: Request,
    ) -> JSONResponse:
        return JSONResponse(dashboard.horizon_performance())

    @mcp.custom_route(
        "/api/dashboard/recent-predictions",
        methods=["GET"],
        name="api-dashboard-recent-predictions",
    )
    async def dashboard_recent_predictions(
        request: Request,
    ) -> JSONResponse:
        return JSONResponse(dashboard.recent_predictions())

    @mcp.custom_route(
        "/api/stocks/{stock_id}/monitoring",
        methods=["POST"],
        name="api-stock-monitoring",
    )
    async def set_stock_monitoring(request: Request) -> JSONResponse:
        stock_id = request.path_params["stock_id"]
        try:
            body = await request.json()
        except Exception:
            return _error(400, "INVALID_JSON", "Request body must be valid JSON")
        if not isinstance(body, dict) or not isinstance(body.get("enabled"), bool):
            return _error(
                422,
                "INVALID_BODY",
                "Field 'enabled' must be a boolean",
            )
        try:
            result = service.set_stock_enabled(
                StockReference(stock_id=stock_id),
                body["enabled"],
            )
        except StockNotFound as exc:
            return _error(404, "STOCK_NOT_FOUND", str(exc))
        return JSONResponse(result)

    @mcp.custom_route(
        "/api/predictions/{prediction_id}",
        methods=["DELETE"],
        name="api-prediction-delete",
    )
    async def delete_prediction(request: Request) -> JSONResponse:
        prediction_id = request.path_params["prediction_id"]
        deleted = service.repository.delete_prediction(prediction_id)
        if not deleted:
            return _error(
                404,
                "PREDICTION_NOT_FOUND",
                "Prediction was not found",
            )
        return JSONResponse({"success": True, "prediction_id": prediction_id})

    @mcp.custom_route(
        "/api/dashboard/refresh-prices",
        methods=["POST"],
        name="api-dashboard-refresh-prices",
    )
    async def refresh_prices(request: Request) -> JSONResponse:
        stocks, _ = service.repository.list_stocks(
            enabled_only=True, limit=500, cursor=None
        )
        if not stocks:
            return JSONResponse(
                {"success": True, "updated": 0, "prices": {}, "skipped": []}
            )

        instrument_map: dict[str, dict] = {}
        for stock in stocks:
            exchange = (stock.get("exchange") or "NSE").upper()
            symbol = (stock.get("trading_symbol") or "").upper()
            if symbol:
                instrument_map[f"{exchange}:{symbol}"] = stock

        client = KiteMcpClient(
            url=active_settings.kite_mcp_url,
            token=active_settings.kite_mcp_token,
        )
        try:
            prices = await client.fetch_ltp(list(instrument_map.keys()))
        except KiteMcpError as exc:
            return _error(502, "KITE_MCP_ERROR", str(exc))
        except Exception as exc:
            return _error(
                502,
                "KITE_MCP_ERROR",
                f"Failed to fetch live prices from Kite MCP: {exc}",
            )

        now = datetime.now(timezone.utc)
        updated: dict[str, float] = {}
        skipped: list[str] = []
        for instrument, stock in instrument_map.items():
            price = prices.get(instrument)
            if price is None:
                skipped.append(instrument)
                continue
            service.save_market_snapshot(
                SnapshotCreate(
                    stock_id=stock["stock_id"],
                    trading_symbol=stock["trading_symbol"],
                    exchange=stock.get("exchange", "NSE"),
                    price=price,
                    snapshot_timestamp=now,
                    source="kite-mcp",
                )
            )
            updated[instrument] = price

        return JSONResponse(
            {
                "success": True,
                "updated": len(updated),
                "prices": updated,
                "skipped": skipped,
            }
        )
