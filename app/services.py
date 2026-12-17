from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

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
from app.repository import ConflictError, Repository


class ServiceError(Exception):
    pass


class StockNotFound(ServiceError):
    pass


class PredictionNotFound(ServiceError):
    pass


class DuplicateError(ServiceError):
    pass


def _utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dump(model: Any) -> dict[str, Any]:
    data = model.model_dump(mode="json", exclude_none=False)
    for field in (
        "analysis_timestamp",
        "reassessment_timestamp",
        "timestamp",
    ):
        if data.get(field):
            data[field] = _utc(
                datetime.fromisoformat(data[field])
            ).isoformat()
    return data


def _ohlc_dump(bar: Any) -> dict[str, Any]:
    data = bar.model_dump(mode="json")
    data["timestamp"] = _utc(bar.timestamp).isoformat()
    return data


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def _get_or_raise(repository: Repository, stock_id: str) -> dict[str, Any]:
    stock = repository.get_stock(stock_id)
    if not stock:
        raise StockNotFound(f"Stock {stock_id} was not found")
    return stock


def _prediction_or_raise(repository: Repository, prediction_id: str) -> dict[str, Any]:
    prediction = repository.get_prediction(prediction_id)
    if not prediction:
        raise PredictionNotFound(f"Prediction {prediction_id} was not found")
    return prediction


def _percentage_change(current: float, reference: float) -> float:
    return round(((current - reference) / reference) * 100, 6)


def _horizon_end(
    prediction_timestamp: datetime, horizon: str
) -> datetime:
    durations = {
        "1 day": timedelta(days=1),
        "1 week": timedelta(days=7),
        "1 month": timedelta(days=30),
    }
    return prediction_timestamp + durations[horizon]


def _actual_direction(
    actual_price: float, reference_price: float
) -> str:
    movement = _percentage_change(actual_price, reference_price)
    if abs(movement) <= 1.0:
        return "SIDEWAYS"
    return "UP" if actual_price > reference_price else "DOWN"


def _performance_summary(evaluations: list[dict[str, Any]]) -> dict[str, Any]:
    directional = [
        v["directional_accuracy"]
        for v in evaluations
        if v["directional_accuracy"] is not None
    ]
    outcomes = [v["prediction_outcome"] for v in evaluations]
    target_hits = [
        v["target_hit"] for v in evaluations if v["target_hit"] is not None
    ]
    stop_hits = [
        v["stop_loss_hit"] for v in evaluations if v["stop_loss_hit"] is not None
    ]
    returns = [
        v["hypothetical_trading_return_percentage"]
        for v in evaluations
        if v.get("hypothetical_trading_return_percentage") is not None
    ]
    return {
        "evaluation_count": len(evaluations),
        "directional_accuracy_percentage": round(
            sum(1 for value in directional if value) / len(directional) * 100, 2
        )
        if directional
        else None,
        "target_hit_percentage": round(
            sum(1 for value in target_hits if value) / len(target_hits) * 100, 2
        )
        if target_hits
        else None,
        "stop_loss_hit_percentage": round(
            sum(1 for value in stop_hits if value) / len(stop_hits) * 100, 2
        )
        if stop_hits
        else None,
        "outcome_counts": {
            outcome: outcomes.count(outcome)
            for outcome in ("CORRECT", "INCORRECT", "PARTIAL", "NEUTRAL")
        },
        "average_hypothetical_return_percentage": round(
            sum(returns) / len(returns), 6
        )
        if returns
        else None,
        "actual_realised_return_percentage": None,
        "actual_realised_return_basis": "NOT_SUPPLIED",
    }


class StockAnalysisService:
    def __init__(self, repository: Repository) -> None:
        self.repository = repository

    def ping(self) -> bool:
        return self.repository.ping()

    def add_stock(self, request: StockCreate) -> dict[str, Any]:
        data = _dump(request)
        stock_id = str(uuid4())
        now = _now()
        data.update(
            {
                "stock_id": stock_id,
                "active": True,
                "added_at": now,
                "updated_at": now,
                "deleted_at": None,
            }
        )
        data.pop("idempotency_key", None)
        try:
            created = self.repository.add_stock(data, request.idempotency_key)
        except ConflictError as exc:
            raise DuplicateError(str(exc)) from exc
        return {"success": True, "stock": _jsonable(created)}

    def update_stock(self, request: StockUpdate) -> dict[str, Any]:
        stock_id = str(request.stock_id)
        _get_or_raise(self.repository, stock_id)
        changes = request.model_dump(
            mode="json", exclude={"stock_id"}, exclude_unset=True
        )
        changes["updated_at"] = _now()
        updated = self.repository.update_stock(stock_id, changes)
        return {"success": True, "stock": _jsonable(updated)}

    def remove_stock(self, request: StockReference) -> dict[str, Any]:
        stock_id = str(request.stock_id)
        _get_or_raise(self.repository, stock_id)
        now = _now()
        updated = self.repository.update_stock(
            stock_id,
            {
                "enabled": False,
                "active": False,
                "deleted_at": now,
                "updated_at": now,
            },
        )
        return {"success": True, "stock": _jsonable(updated)}

    def set_stock_enabled(
        self, request: StockReference, enabled: bool
    ) -> dict[str, Any]:
        stock_id = str(request.stock_id)
        _get_or_raise(self.repository, stock_id)
        now = _now()
        changes = {"enabled": enabled, "active": enabled, "updated_at": now}
        if enabled:
            changes["deleted_at"] = None
        updated = self.repository.update_stock(stock_id, changes)
        return {"success": True, "stock": _jsonable(updated)}

    def list_stocks(self, request: StockList) -> dict[str, Any]:
        values, cursor = self.repository.list_stocks(
            request.enabled_only, request.limit, request.cursor
        )
        return {
            "success": True,
            "stocks": _jsonable(values),
            "count": len(values),
            "next_cursor": cursor,
        }

    def search_stocks(self, request: StockSearch) -> dict[str, Any]:
        values = self.repository.search_stocks(
            request.query, request.exchange, request.enabled_only, request.limit
        )
        return {"success": True, "stocks": _jsonable(values), "count": len(values)}

    def get_stock_details(self, request: StockReference) -> dict[str, Any]:
        stock = _get_or_raise(self.repository, str(request.stock_id))
        return {"success": True, "stock": _jsonable(stock)}

    def save_prediction(self, request: PredictionCreate) -> dict[str, Any]:
        stock = _get_or_raise(self.repository, str(request.stock_id))
        if request.amends_prediction_id:
            original = _prediction_or_raise(
                self.repository, str(request.amends_prediction_id)
            )
            if original["stock_id"] != str(request.stock_id):
                raise ServiceError(
                    "An amendment must reference a prediction for the same stock"
                )
            version = original.get("version", 1) + 1
        else:
            version = 1
        data = _dump(request)
        data.pop("idempotency_key", None)
        data.update(
            {
                "prediction_id": str(uuid4()),
                "trading_symbol": stock["trading_symbol"],
                "exchange": stock["exchange"],
                "status": "OPEN",
                "version": version,
                "created_at": _now(),
            }
        )
        try:
            created = self.repository.save_prediction(data, request.idempotency_key)
        except ConflictError as exc:
            raise DuplicateError(str(exc)) from exc
        return {"success": True, "prediction": _jsonable(created)}

    def get_prediction(self, request: PredictionReference) -> dict[str, Any]:
        prediction = _prediction_or_raise(
            self.repository, str(request.prediction_id)
        )
        return {"success": True, "prediction": _jsonable(prediction)}

    def get_previous_predictions(
        self, request: PreviousPredictionInput
    ) -> dict[str, Any]:
        _get_or_raise(self.repository, str(request.stock_id))
        values, cursor = self.repository.list_predictions(
            stock_id=str(request.stock_id),
            before_timestamp=_utc(request.before_timestamp).isoformat(),
            limit=request.limit,
            cursor=request.cursor,
        )
        return {
            "success": True,
            "predictions": _jsonable(values),
            "count": len(values),
            "next_cursor": cursor,
        }

    def get_latest_prediction(self, request: StockReference) -> dict[str, Any]:
        _get_or_raise(self.repository, str(request.stock_id))
        values, _ = self.repository.list_predictions(
            stock_id=str(request.stock_id), limit=1
        )
        if not values:
            raise PredictionNotFound("No prediction exists for this stock")
        return {"success": True, "prediction": _jsonable(values[0])}

    def get_predictions_by_stock(
        self, request: PredictionHistoryInput
    ) -> dict[str, Any]:
        if request.stock_id:
            _get_or_raise(self.repository, str(request.stock_id))
        values, cursor = self.repository.list_predictions(
            stock_id=str(request.stock_id) if request.stock_id else None,
            limit=request.limit,
            cursor=request.cursor,
        )
        return {
            "success": True,
            "predictions": _jsonable(values),
            "count": len(values),
            "next_cursor": cursor,
        }

    def get_predictions_by_date(
        self, request: PredictionDateInput
    ) -> dict[str, Any]:
        values, cursor = self.repository.list_predictions(
            analysis_date=request.analysis_date.isoformat(),
            limit=request.limit,
            cursor=request.cursor,
        )
        return {
            "success": True,
            "predictions": _jsonable(values),
            "count": len(values),
            "next_cursor": cursor,
        }

    def get_predictions_by_status(
        self, request: PredictionStatusInput
    ) -> dict[str, Any]:
        if request.status != "EVALUATED":
            values, cursor = self.repository.list_predictions(
                status=request.status,
                limit=request.limit,
                cursor=request.cursor,
            )
            return {
                "success": True,
                "predictions": _jsonable(values),
                "count": len(values),
                "next_cursor": cursor,
            }
        evaluations, cursor = self.repository.list_evaluations(
            limit=request.limit, cursor=request.cursor
        )
        predictions = []
        for evaluation in evaluations:
            prediction = self.repository.get_prediction(evaluation["prediction_id"])
            if prediction:
                predictions.append({**prediction, "evaluation": evaluation})
        return {
            "success": True,
            "predictions": _jsonable(predictions),
            "count": len(predictions),
            "next_cursor": cursor,
        }

    def save_midday_reassessment(
        self, request: ReassessmentCreate
    ) -> dict[str, Any]:
        prediction = _prediction_or_raise(
            self.repository, str(request.original_prediction_id)
        )
        data = _dump(request)
        data.pop("idempotency_key", None)
        data.update(
            {
                "reassessment_id": str(uuid4()),
                "stock_id": prediction["stock_id"],
                "morning_reference_price": prediction["reference_price"],
                "price_change_percentage": _percentage_change(
                    request.current_market_price, prediction["reference_price"]
                ),
                "created_at": _now(),
            }
        )
        try:
            created = self.repository.save_reassessment(
                data, request.idempotency_key
            )
        except ConflictError as exc:
            raise DuplicateError(str(exc)) from exc
        return {"success": True, "reassessment": _jsonable(created)}

    def get_midday_reassessments(
        self, request: ReassessmentListInput
    ) -> dict[str, Any]:
        _prediction_or_raise(self.repository, str(request.original_prediction_id))
        values, cursor = self.repository.list_reassessments(
            str(request.original_prediction_id), request.limit, request.cursor
        )
        return {
            "success": True,
            "reassessments": _jsonable(values),
            "count": len(values),
            "next_cursor": cursor,
        }

    def save_market_snapshot(self, request: SnapshotCreate) -> dict[str, Any]:
        _get_or_raise(self.repository, str(request.stock_id))
        data = _dump(request)
        data.pop("idempotency_key", None)
        data.update({"snapshot_id": str(uuid4()), "created_at": _now()})
        try:
            created = self.repository.save_snapshot(data, request.idempotency_key)
        except ConflictError as exc:
            raise DuplicateError(str(exc)) from exc
        return {"success": True, "snapshot": _jsonable(created)}

    def get_market_snapshots(self, request: SnapshotListInput) -> dict[str, Any]:
        _get_or_raise(self.repository, str(request.stock_id))
        values, cursor = self.repository.list_snapshots(
            str(request.stock_id), request.limit, request.cursor
        )
        return {
            "success": True,
            "snapshots": _jsonable(values),
            "count": len(values),
            "next_cursor": cursor,
        }

    def get_latest_market_snapshot(
        self, request: StockReference
    ) -> dict[str, Any]:
        _get_or_raise(self.repository, str(request.stock_id))
        values, _ = self.repository.list_snapshots(str(request.stock_id), 1, None)
        if not values:
            raise ServiceError("No market snapshot exists for this stock")
        return {"success": True, "snapshot": _jsonable(values[0])}

    def _evaluate(self, request: EvaluationInput) -> dict[str, Any]:
        prediction = _prediction_or_raise(
            self.repository, str(request.prediction_id)
        )
        reference = prediction["reference_price"]
        actual = request.actual_price
        actual_timestamp = _utc(request.actual_timestamp)
        prediction_timestamp = _utc(
            datetime.fromisoformat(prediction["analysis_timestamp"])
        )
        movement = round(actual - reference, 6)
        movement_pct = _percentage_change(actual, reference)
        predicted_direction = prediction["expected_direction"]
        actual_direction = _actual_direction(actual, reference)
        direction_correct = actual_direction == predicted_direction

        bars = []
        for bar in request.market_bars:
            dumped = _ohlc_dump(bar)
            bar_timestamp = _utc(datetime.fromisoformat(dumped["timestamp"]))
            if prediction_timestamp <= bar_timestamp <= actual_timestamp:
                bars.append(dumped)
        if request.actual_ohlc:
            dumped = _ohlc_dump(request.actual_ohlc)
            bar_timestamp = _utc(datetime.fromisoformat(dumped["timestamp"]))
            if prediction_timestamp <= bar_timestamp <= actual_timestamp:
                bars.append(dumped)
        bars.sort(key=lambda item: item["timestamp"])

        target = prediction.get("target_price")
        stop = prediction.get("stop_loss")
        target_hit: bool | None = None
        stop_loss_hit: bool | None = None
        hit_ordering_reliable = False
        ambiguous_level_touch = False
        target_time: str | None = None
        stop_time: str | None = None
        if bars and target is not None and stop is not None:
            target_times = []
            stop_times = []
            for bar in bars:
                if predicted_direction == "UP":
                    target_touched = bar["high"] >= target
                    stop_touched = bar["low"] <= stop
                else:
                    target_touched = bar["low"] <= target
                    stop_touched = bar["high"] >= stop
                if target_touched and stop_touched:
                    ambiguous_level_touch = True
                if target_touched:
                    target_times.append(bar["timestamp"])
                if stop_touched:
                    stop_times.append(bar["timestamp"])
            target_time = target_times[0] if target_times else None
            stop_time = stop_times[0] if stop_times else None
            target_hit = target_time is not None
            stop_loss_hit = stop_time is not None
            hit_ordering_reliable = (
                target_time is not None or stop_time is not None
            ) and not ambiguous_level_touch
            if target_time and stop_time and target_time == stop_time:
                ambiguous_level_touch = True
                hit_ordering_reliable = False

        mfe: float | None = None
        mae: float | None = None
        if bars and predicted_direction != "SIDEWAYS":
            if predicted_direction == "UP":
                mfe = round(
                    (max(bar["high"] for bar in bars) - reference)
                    / reference
                    * 100,
                    6,
                )
                mae = round(
                    (reference - min(bar["low"] for bar in bars))
                    / reference
                    * 100,
                    6,
                )
            else:
                mfe = round(
                    (reference - min(bar["low"] for bar in bars))
                    / reference
                    * 100,
                    6,
                )
                mae = round(
                    (max(bar["high"] for bar in bars) - reference)
                    / reference
                    * 100,
                    6,
                )

        transaction_cost = (
            request.brokerage_percentage
            + request.taxes_percentage
            + request.slippage_percentage
        )
        entry = prediction.get("suggested_entry_price")
        hypothetical_return = None
        hypothetical_short_return = None
        if entry and prediction["decision"] == "BUY":
            hypothetical_return = round(
                ((actual - entry) / entry * 100) - transaction_cost, 6
            )
        elif entry and prediction["decision"] == "SELL":
            hypothetical_short_return = round(
                ((entry - actual) / entry * 100) - transaction_cost, 6
            )

        actual_return_percentage = (
            hypothetical_return
            if hypothetical_return is not None
            else hypothetical_short_return
            if hypothetical_short_return is not None
            else movement_pct
        )
        horizon_complete = actual_timestamp >= _horizon_end(
            prediction_timestamp, prediction["prediction_horizon"]
        )

        if (
            request.market_calendar_status != "TRADING_DAY"
            or request.corporate_action_context
        ):
            outcome = "AMBIGUOUS"
            direction_correct = None
            explanation = "Historical OHLC data is insufficient or invalid"
        elif not bars:
            outcome = "EXPIRED" if horizon_complete else "OPEN"
            direction_correct = None
            explanation = (
                "Historical OHLC data is missing after the horizon ended"
                if horizon_complete
                else "Historical OHLC data is missing and horizon remains open"
            )
        elif ambiguous_level_touch:
            outcome = "AMBIGUOUS"
            direction_correct = None
            explanation = (
                "Target and stop-loss touched in the same candle without "
                "lower-timeframe ordering evidence"
            )
        elif target_time and stop_time and target_time < stop_time:
            outcome = "TARGET_HIT"
            explanation = "Target was reached before the stop-loss"
        elif target_time and stop_time and stop_time < target_time:
            outcome = "STOP_LOSS_HIT"
            explanation = "Stop-loss was reached before the target"
        elif target_time:
            outcome = "TARGET_HIT"
            explanation = "Target was reached"
        elif stop_time:
            outcome = "STOP_LOSS_HIT"
            explanation = "Stop-loss was reached"
        elif not horizon_complete:
            outcome = "OPEN"
            direction_correct = None
            explanation = "Prediction horizon has not completed"
        else:
            outcome = (
                "DIRECTION_CORRECT"
                if direction_correct
                else "DIRECTION_WRONG"
            )
            explanation = (
                "Actual direction matched the predicted direction"
                if direction_correct
                else "Actual direction differed from the predicted direction"
            )

        if outcome in ("TARGET_HIT", "DIRECTION_CORRECT"):
            successful: bool | None = True
        elif outcome in ("STOP_LOSS_HIT", "DIRECTION_WRONG", "INVALIDATED"):
            successful = False
        else:
            successful = None

        reasons = []
        if not bars:
            reasons.append("No intraday market bars were supplied")
        if target is None or stop is None:
            reasons.append("Target or stop-loss was not supplied")
        if bars and (target is None or stop is None):
            reasons.append("Target/stop hit ordering cannot be established")
        if request.market_calendar_status != "TRADING_DAY":
            reasons.append(
                f"Market calendar status is {request.market_calendar_status}"
            )
        if request.corporate_action_context:
            reasons.append(
                f"Corporate action context supplied: "
                f"{request.corporate_action_context}"
            )
        reasons.extend(request.data_quality_notes)

        actual_high = max(bar["high"] for bar in bars) if bars else actual
        actual_low = min(bar["low"] for bar in bars) if bars else actual
        if outcome == "TARGET_HIT":
            actual_exit_price = target
        elif outcome == "STOP_LOSS_HIT":
            actual_exit_price = stop
        else:
            actual_exit_price = actual

        risk = abs(entry - stop) if entry and stop else None
        risk_reward_achieved = (
            round(actual_return_percentage / risk, 6)
            if actual_return_percentage is not None and risk
            else None
        )
        evaluation_method = (
            "AMBIGUOUS_MARKET_DATA"
            if outcome == "AMBIGUOUS"
            else "OHLC_LEVEL_ORDERING"
            if bars
            else "MISSING_HISTORICAL_DATA"
        )

        data = {
            "evaluation_id": str(uuid4()),
            "prediction_id": str(request.prediction_id),
            "stock_id": prediction["stock_id"],
            "stock_symbol": prediction["trading_symbol"],
            "prediction_timestamp": prediction["analysis_timestamp"],
            "evaluation_timestamp": actual_timestamp.isoformat(),
            "prediction_horizon": prediction["prediction_horizon"],
            "reference_price": reference,
            "predicted_direction": predicted_direction,
            "actual_direction": actual_direction,
            "decision": prediction["decision"],
            "entry_price": entry,
            "target_price": target,
            "stop_loss": stop,
            "analysis_timestamp": prediction["analysis_timestamp"],
            "actual_price": actual,
            "actual_high": actual_high,
            "actual_low": actual_low,
            "actual_exit_price": actual_exit_price,
            "market_bars": bars,
            "actual_timestamp": actual_timestamp.isoformat(),
            "absolute_price_movement": movement,
            "percentage_price_movement": movement_pct,
            "directional_accuracy": direction_correct,
            "target_hit": target_hit,
            "stop_loss_hit": stop_loss_hit,
            "direction_correct": direction_correct,
            "successful": successful,
            "outcome": outcome,
            "actual_return_percentage": actual_return_percentage,
            "risk_reward_achieved": risk_reward_achieved,
            "evaluation_method": evaluation_method,
            "confidence_score": prediction.get("confidence_score"),
            "hit_ordering_reliable": hit_ordering_reliable,
            "maximum_favourable_excursion_percentage": mfe,
            "maximum_adverse_excursion_percentage": mae,
            "hypothetical_trading_return_percentage": hypothetical_return,
            "hypothetical_short_return_percentage": hypothetical_short_return,
            "actual_realised_return_percentage": None,
            "actual_realised_return_basis": "NOT_SUPPLIED",
            "transaction_cost_percentage": transaction_cost,
            "prediction_outcome": outcome,
            "data_quality": (
                "INTRADAY_OHLC"
                if bars
                else "MISSING_HISTORICAL_DATA"
            ),
            "insufficient_data_reasons": reasons,
            "market_calendar_status": request.market_calendar_status,
            "corporate_action_context": request.corporate_action_context,
            "data_quality_notes": request.data_quality_notes,
            "reasoning": (
                f"{prediction.get('reasoning', '')} "
                f"Evaluation: {explanation}"
            ).strip(),
            "created_at": _now(),
            "updated_at": _now(),
        }
        try:
            created = self.repository.save_evaluation(
                data, request.idempotency_key
            )
        except ConflictError as exc:
            raise DuplicateError(str(exc)) from exc
        return created

    def evaluate_prediction(self, request: EvaluationInput) -> dict[str, Any]:
        created = self._evaluate(request)
        return {"success": True, "evaluation": _jsonable(created)}

    def evaluate_stock_predictions(
        self, request: EvaluateStockInput
    ) -> dict[str, Any]:
        _get_or_raise(self.repository, str(request.stock_id))
        evaluations = []
        for item in request.evaluations:
            prediction = self.repository.get_prediction(str(item.prediction_id))
            if (
                not prediction
                or prediction["stock_id"] != str(request.stock_id)
            ):
                raise PredictionNotFound(
                    f"Prediction {item.prediction_id} does not belong to stock "
                    f"{request.stock_id}"
                )
            evaluations.append(self._evaluate(item))
        return {
            "success": True,
            "evaluations": _jsonable(evaluations),
            "count": len(evaluations),
        }

    def _performance(
        self, stock_id: str | None, horizon: str | None
    ) -> dict[str, Any]:
        values, _ = self.repository.list_evaluations(
            stock_id=stock_id, horizon=horizon, limit=500
        )
        summary = _performance_summary(values)
        summary.update(
            {"stock_id": stock_id, "prediction_horizon": horizon}
        )
        return summary

    def get_stock_performance(
        self, request: PerformanceInput
    ) -> dict[str, Any]:
        if request.stock_id is None:
            raise ServiceError("stock_id is required")
        _get_or_raise(self.repository, str(request.stock_id))
        return {
            "success": True,
            "performance": self._performance(
                str(request.stock_id), request.horizon
            ),
        }

    def get_overall_performance(
        self, request: PerformanceInput
    ) -> dict[str, Any]:
        return {
            "success": True,
            "performance": self._performance(None, request.horizon),
        }

    def get_accuracy_report(
        self, request: PerformanceInput
    ) -> dict[str, Any]:
        if request.stock_id:
            _get_or_raise(self.repository, str(request.stock_id))
        return {
            "success": True,
            "accuracy_report": self._performance(
                str(request.stock_id) if request.stock_id else None,
                request.horizon,
            ),
        }

    def get_horizon_performance(
        self, request: PerformanceInput
    ) -> dict[str, Any]:
        if request.horizon is None:
            raise ServiceError("horizon is required")
        return {
            "success": True,
            "performance": self._performance(
                str(request.stock_id) if request.stock_id else None,
                request.horizon,
            ),
        }

    def get_dashboard_summary(self) -> dict[str, Any]:
        stocks, _ = self.repository.list_stocks(
            enabled_only=True, limit=500, cursor=None
        )
        predictions, _ = self.repository.list_predictions(limit=500)
        evaluations, _ = self.repository.list_evaluations(limit=500)
        open_predictions = [
            v for v in predictions if v["status"] == "OPEN"
        ]
        return {
            "success": True,
            "summary": {
                "active_stock_count": len(stocks),
                "open_prediction_count": len(open_predictions),
                "prediction_count": len(predictions),
                "evaluation_count": len(evaluations),
                "performance": _performance_summary(evaluations),
            },
        }

    def get_daily_report(self, request: DailyReportInput) -> dict[str, Any]:
        date_string = request.analysis_date.isoformat()
        existing = self.repository.get_daily_report(date_string)
        if existing:
            return {"success": True, "report": _jsonable(existing)}

        stocks, _ = self.repository.list_stocks(
            enabled_only=True, limit=500, cursor=None
        )
        predictions, _ = self.repository.list_predictions(
            analysis_date=date_string, limit=500
        )
        evaluations, _ = self.repository.list_evaluations(limit=500)
        evaluations = [
            v
            for v in evaluations
            if v["actual_timestamp"][0:10] == date_string
        ]
        reassessment_count = 0
        snapshot_count = 0
        for prediction in predictions:
            reassessments, _ = self.repository.list_reassessments(
                prediction["prediction_id"], 500, None
            )
            reassessment_count += len(
                [
                    v
                    for v in reassessments
                    if v["reassessment_timestamp"][0:10] == date_string
                ]
            )
        for stock in stocks:
            snapshots, _ = self.repository.list_snapshots(
                stock["stock_id"], 500, None
            )
            snapshot_count += len(
                [
                    v
                    for v in snapshots
                    if v["timestamp"][0:10] == date_string
                ]
            )
        report = {
            "analysis_date": date_string,
            "active_stock_count": len(stocks),
            "prediction_count": len(predictions),
            "reassessment_count": reassessment_count,
            "snapshot_count": snapshot_count,
            "evaluation_count": len(evaluations),
            "performance": _performance_summary(evaluations),
            "generated_at": _now(),
        }
        self.repository.save_daily_report(report)
        return {"success": True, "report": _jsonable(report)}

    def get_stock_comparison(
        self, request: StockComparisonInput
    ) -> dict[str, Any]:
        comparison = []
        for stock_id in request.stock_ids:
            stock = _get_or_raise(self.repository, str(stock_id))
            comparison.append(
                {
                    "stock_id": str(stock_id),
                    "trading_symbol": stock["trading_symbol"],
                    "exchange": stock["exchange"],
                    "performance": self._performance(str(stock_id), None),
                }
            )
        return {"success": True, "comparison": _jsonable(comparison)}

    def get_prediction_history(
        self, request: PredictionHistoryInput
    ) -> dict[str, Any]:
        if request.stock_id:
            _get_or_raise(self.repository, str(request.stock_id))
        predictions, cursor = self.repository.list_predictions(
            stock_id=str(request.stock_id) if request.stock_id else None,
            limit=request.limit,
            cursor=request.cursor,
        )
        history = []
        for prediction in predictions:
            reassessments, _ = self.repository.list_reassessments(
                prediction["prediction_id"], 100, None
            )
            evaluations, _ = self.repository.list_evaluations(limit=500)
            evaluation = next(
                (
                    v
                    for v in evaluations
                    if v["prediction_id"] == prediction["prediction_id"]
                ),
                None,
            )
            history.append(
                {
                    "prediction": prediction,
                    "reassessments": reassessments,
                    "evaluation": evaluation,
                }
            )
        return {
            "success": True,
            "history": _jsonable(history),
            "count": len(history),
            "next_cursor": cursor,
        }
