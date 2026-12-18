from __future__ import annotations

from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.dashboard import DashboardService
from app.models import EvaluationFilterInput, StockReference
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
    mcp: FastMCP, service: StockAnalysisService
) -> None:
    dashboard = DashboardService(service.repository)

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
