from __future__ import annotations

import asyncio
import hmac
import logging
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.auth.settings import (
    AuthSettings,
    ClientRegistrationOptions,
)
from mcp.server.transport_security import TransportSecuritySettings
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.config import Settings
from app.models import (
    DailyReportInput,
    EvaluateStockInput,
    EvaluationInput,
    PerformanceInput,
    PredictionCreate,
    PredictionDateInput,
    PredictionHistoryInput,
    PredictionReference,
    PredictionStatusInput,
    PreviousPredictionInput,
    ReassessmentCreate,
    ReassessmentListInput,
    SnapshotCreate,
    SnapshotListInput,
    StockComparisonInput,
    StockCreate,
    StockList,
    StockReference,
    StockSearch,
    StockUpdate,
)
from app.oauth import OAuthProvider
from app.repository import RepositoryError
from app.services import (
    DuplicateError,
    PredictionNotFound,
    ServiceError,
    StockAnalysisService,
    StockNotFound,
)


LOGGER = logging.getLogger("stock_analysis_mcp")


def _error(code: str, message: str, status: int) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"success": False, "error": {"code": code, "message": message}},
    )


def _tool_call(function):
    try:
        return function()
    except DuplicateError as exc:
        return {
            "success": False,
            "error": {"code": "DUPLICATE", "message": str(exc)},
        }
    except StockNotFound as exc:
        return {
            "success": False,
            "error": {"code": "STOCK_NOT_FOUND", "message": str(exc)},
        }
    except PredictionNotFound as exc:
        return {
            "success": False,
            "error": {"code": "PREDICTION_NOT_FOUND", "message": str(exc)},
        }
    except ServiceError as exc:
        return {
            "success": False,
            "error": {"code": "VALIDATION_ERROR", "message": str(exc)},
        }
    except RepositoryError as exc:
        LOGGER.exception("Repository operation failed")
        return {
            "success": False,
            "error": {
                "code": "REPOSITORY_ERROR",
                "message": "The data store could not complete the request",
            },
        }


def create_mcp_server(
    service: StockAnalysisService,
    allowed_hosts: list[str] | None = None,
    oauth_provider: OAuthProvider | None = None,
    auth_settings: AuthSettings | None = None,
) -> FastMCP:
    mcp = FastMCP(
        "Stock Analysis MCP",
        instructions=(
            "Store and evaluate AI stock predictions. This server does not "
            "generate recommendations or retrieve market prices."
        ),
        stateless_http=True,
        json_response=True,
        auth_server_provider=oauth_provider,
        auth=auth_settings,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=allowed_hosts or ["localhost", "127.0.0.1"],
        ),
    )

    @mcp.tool(name="add_stock")
    def add_stock(request: StockCreate) -> dict:
        return _tool_call(lambda: service.add_stock(request))

    @mcp.tool(name="update_stock")
    def update_stock(request: StockUpdate) -> dict:
        return _tool_call(lambda: service.update_stock(request))

    @mcp.tool(name="remove_stock")
    def remove_stock(request: StockReference) -> dict:
        return _tool_call(lambda: service.remove_stock(request))

    @mcp.tool(name="enable_stock")
    def enable_stock(request: StockReference) -> dict:
        return _tool_call(lambda: service.set_stock_enabled(request, True))

    @mcp.tool(name="disable_stock")
    def disable_stock(request: StockReference) -> dict:
        return _tool_call(lambda: service.set_stock_enabled(request, False))

    @mcp.tool(name="list_stocks")
    def list_stocks(request: StockList) -> dict:
        return _tool_call(lambda: service.list_stocks(request))

    @mcp.tool(name="get_stock_details")
    def get_stock_details(request: StockReference) -> dict:
        return _tool_call(lambda: service.get_stock_details(request))

    @mcp.tool(name="search_stocks")
    def search_stocks(request: StockSearch) -> dict:
        return _tool_call(lambda: service.search_stocks(request))

    @mcp.tool(name="save_prediction")
    def save_prediction(request: PredictionCreate) -> dict:
        return _tool_call(lambda: service.save_prediction(request))

    @mcp.tool(name="get_prediction")
    def get_prediction(request: PredictionReference) -> dict:
        return _tool_call(lambda: service.get_prediction(request))

    @mcp.tool(name="get_previous_predictions")
    def get_previous_predictions(request: PreviousPredictionInput) -> dict:
        return _tool_call(lambda: service.get_previous_predictions(request))

    @mcp.tool(name="get_latest_prediction")
    def get_latest_prediction(request: StockReference) -> dict:
        return _tool_call(lambda: service.get_latest_prediction(request))

    @mcp.tool(name="get_predictions_by_stock")
    def get_predictions_by_stock(request: PredictionHistoryInput) -> dict:
        return _tool_call(lambda: service.get_predictions_by_stock(request))

    @mcp.tool(name="get_predictions_by_date")
    def get_predictions_by_date(request: PredictionDateInput) -> dict:
        return _tool_call(lambda: service.get_predictions_by_date(request))

    @mcp.tool(name="get_predictions_by_status")
    def get_predictions_by_status(request: PredictionStatusInput) -> dict:
        return _tool_call(lambda: service.get_predictions_by_status(request))

    @mcp.tool(name="save_midday_reassessment")
    def save_midday_reassessment(request: ReassessmentCreate) -> dict:
        return _tool_call(lambda: service.save_midday_reassessment(request))

    @mcp.tool(name="get_midday_reassessments")
    def get_midday_reassessments(request: ReassessmentListInput) -> dict:
        return _tool_call(lambda: service.get_midday_reassessments(request))

    @mcp.tool(name="evaluate_prediction")
    def evaluate_prediction(request: EvaluationInput) -> dict:
        return _tool_call(lambda: service.evaluate_prediction(request))

    @mcp.tool(name="evaluate_stock_predictions")
    def evaluate_stock_predictions(request: EvaluateStockInput) -> dict:
        return _tool_call(lambda: service.evaluate_stock_predictions(request))

    @mcp.tool(name="get_stock_performance")
    def get_stock_performance(request: PerformanceInput) -> dict:
        return _tool_call(lambda: service.get_stock_performance(request))

    @mcp.tool(name="get_overall_performance")
    def get_overall_performance(request: PerformanceInput) -> dict:
        return _tool_call(lambda: service.get_overall_performance(request))

    @mcp.tool(name="get_accuracy_report")
    def get_accuracy_report(request: PerformanceInput) -> dict:
        return _tool_call(lambda: service.get_accuracy_report(request))

    @mcp.tool(name="get_horizon_performance")
    def get_horizon_performance(request: PerformanceInput) -> dict:
        return _tool_call(lambda: service.get_horizon_performance(request))

    @mcp.tool(name="save_market_snapshot")
    def save_market_snapshot(request: SnapshotCreate) -> dict:
        return _tool_call(lambda: service.save_market_snapshot(request))

    @mcp.tool(name="get_market_snapshots")
    def get_market_snapshots(request: SnapshotListInput) -> dict:
        return _tool_call(lambda: service.get_market_snapshots(request))

    @mcp.tool(name="get_latest_market_snapshot")
    def get_latest_market_snapshot(request: StockReference) -> dict:
        return _tool_call(lambda: service.get_latest_market_snapshot(request))

    @mcp.tool(name="get_dashboard_summary")
    def get_dashboard_summary() -> dict:
        return _tool_call(service.get_dashboard_summary)

    @mcp.tool(name="get_daily_report")
    def get_daily_report(request: DailyReportInput) -> dict:
        return _tool_call(lambda: service.get_daily_report(request))

    @mcp.tool(name="get_stock_comparison")
    def get_stock_comparison(request: StockComparisonInput) -> dict:
        return _tool_call(lambda: service.get_stock_comparison(request))

    @mcp.tool(name="get_prediction_history")
    def get_prediction_history(request: PredictionHistoryInput) -> dict:
        return _tool_call(lambda: service.get_prediction_history(request))

    @mcp.custom_route("/health", methods=["GET"], name="health")
    async def health(request: Request) -> JSONResponse:
        try:
            healthy = service.ping()
        except RepositoryError:
            LOGGER.exception("Health check failed")
            return JSONResponse(
                status_code=503,
                content={
                    "status": "unhealthy",
                    "error": {"code": "DATASTORE_UNAVAILABLE"},
                },
            )
        return JSONResponse(
            {
                "status": "healthy" if healthy else "unhealthy",
                "service": "stock-analysis-mcp",
            }
        )

    return mcp


class RateLimiter:
    def __init__(self, limit_per_minute: int) -> None:
        self.limit = limit_per_minute
        self.events: dict[str, list[float]] = defaultdict(list)

    def allowed(self, client: str) -> bool:
        now = time.monotonic()
        cutoff = now - 60
        events = [value for value in self.events[client] if value > cutoff]
        self.events[client] = events
        if len(events) >= self.limit:
            return False
        events.append(now)
        return True


def _keepalive_target(settings: Settings) -> str | None:
    target = settings.keepalive_url or settings.render_external_url
    if not target:
        return None
    target = target.rstrip("/")
    if target.endswith("/health"):
        return target
    return f"{target}/health"


async def keepalive_loop(url: str, interval_seconds: float) -> None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        while True:
            try:
                response = await client.get(url)
                response.raise_for_status()
                LOGGER.info("keepalive_ping status=%s url=%s", response.status_code, url)
            except httpx.HTTPError as exc:
                LOGGER.warning("keepalive_ping_failed url=%s error=%s", url, exc)
            await asyncio.sleep(interval_seconds)


class ApiKeyMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app,
        settings: Settings,
        limiter: RateLimiter,
        oauth_enabled: bool,
    ) -> None:
        super().__init__(app)
        self.settings = settings
        self.limiter = limiter
        self.oauth_enabled = oauth_enabled

    async def dispatch(self, request: Request, call_next):
        request_id = str(uuid4())
        request.state.request_id = request_id
        started = time.monotonic()
        path = request.url.path

        if path.startswith("/mcp"):
            supplied = request.headers.get("x-api-key")
            if supplied:
                if not self.settings.mcp_api_key or not hmac.compare_digest(
                    supplied, self.settings.mcp_api_key
                ):
                    response = _error(
                        "UNAUTHORIZED",
                        "A valid API key is required",
                        401,
                    )
                    response.headers["X-Request-ID"] = request_id
                    return response
                headers = [
                    (key, value)
                    for key, value in request.scope["headers"]
                    if key.lower() != b"authorization"
                ]
                headers.append(
                    (b"authorization", f"Bearer {supplied}".encode())
                )
                request.scope["headers"] = headers
            elif not self.oauth_enabled and not request.headers.get(
                "authorization"
            ):
                response = _error(
                    "UNAUTHORIZED",
                    "A valid API key is required",
                    401,
                )
                response.headers["X-Request-ID"] = request_id
                return response

            if not self.limiter.allowed(
                request.client.host if request.client else "unknown"
            ):
                response = _error(
                    "RATE_LIMITED",
                    "Too many requests",
                    429,
                )
            else:
                response = await call_next(request)
        else:
            response = await call_next(request)

        response.headers["X-Request-ID"] = request_id
        LOGGER.info(
            "request_id=%s method=%s path=%s status=%s duration_ms=%.2f",
            request_id,
            request.method,
            path,
            response.status_code,
            (time.monotonic() - started) * 1000,
        )
        return response


def create_app(service: StockAnalysisService, settings: Settings):
    allowed_hosts = [
        host.strip()
        for host in settings.mcp_allowed_hosts.split(",")
        if host.strip()
    ]
    oauth_provider = None
    auth_settings = None
    if settings.render_external_url:
        public_url = settings.render_external_url.rstrip("/")
        mcp_url = f"{public_url}/mcp"
        oauth_provider = OAuthProvider(
            resource_url=mcp_url,
            api_key=settings.mcp_api_key,
            client_id=settings.oauth_client_id,
            client_secret=(
                settings.oauth_client_secret or settings.mcp_api_key
            ),
            allowed_redirect_uri=settings.oauth_allowed_redirect_uri,
        )
        auth_settings = AuthSettings(
            issuer_url=public_url,
            resource_server_url=mcp_url,
            validate_token_resource=True,
            required_scopes=["mcp"],
            client_registration_options=ClientRegistrationOptions(
                enabled=False,
                valid_scopes=["mcp"],
                default_scopes=["mcp"],
            ),
        )

    mcp = create_mcp_server(
        service,
        allowed_hosts,
        oauth_provider,
        auth_settings,
    )
    app = mcp.streamable_http_app()
    original_lifespan = app.router.lifespan_context
    keepalive_target = _keepalive_target(settings)

    @asynccontextmanager
    async def combined_lifespan(application):
        async with original_lifespan(application):
            keepalive_task = None
            if keepalive_target:
                keepalive_task = asyncio.create_task(
                    keepalive_loop(
                        keepalive_target,
                        settings.keepalive_interval_seconds,
                    )
                )
            try:
                yield
            finally:
                if keepalive_task:
                    keepalive_task.cancel()
                    try:
                        await keepalive_task
                    except asyncio.CancelledError:
                        pass

    app.router.lifespan_context = combined_lifespan
    app.add_middleware(
        ApiKeyMiddleware,
        settings=settings,
        limiter=RateLimiter(settings.rate_limit_per_minute),
        oauth_enabled=auth_settings is not None,
    )
    return app
