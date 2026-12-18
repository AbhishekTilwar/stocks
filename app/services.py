from __future__ import annotations

import json
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from app.models import (
    DailyReportInput,
    EvaluateStockInput,
    EvaluationHistoryInput,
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


LOGGER = logging.getLogger("stock_analysis_mcp")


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
    statuses = [
        v.get("evaluation_status", v.get("outcome"))
        for v in evaluations
    ]
    target_hits = sum(1 for status in statuses if status == "TARGET_HIT")
    stop_hits = sum(1 for status in statuses if status == "STOP_LOSS_HIT")
    completed = target_hits + stop_hits
    by_symbol: dict[str, dict[str, int]] = {}
    by_horizon: dict[str, dict[str, int]] = {}
    by_confidence: dict[str, dict[str, int]] = {}
    for evaluation in evaluations:
        symbol = evaluation.get("symbol", evaluation.get("stock_symbol", "UNKNOWN"))
        horizon = evaluation.get("prediction_horizon", "UNKNOWN")
        confidence = evaluation.get("confidence_score")
        confidence_band = (
            "0-49" if confidence is not None and confidence < 50
            else "50-74" if confidence is not None and confidence < 75
            else "75-100" if confidence is not None
            else "UNKNOWN"
        )
        for grouping, key in (
            (by_symbol, symbol),
            (by_horizon, horizon),
            (by_confidence, confidence_band),
        ):
            counts = grouping.setdefault(key, {"target_hits": 0, "stop_loss_hits": 0})
            status = evaluation.get(
                "evaluation_status", evaluation.get("outcome")
            )
            counts["target_hits"] += status == "TARGET_HIT"
            counts["stop_loss_hits"] += status == "STOP_LOSS_HIT"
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
        "total_predictions": len(evaluations),
        "entry_triggered_predictions": sum(
            1 for v in evaluations if v.get("entry_triggered") is True
        ),
        "pending_entry_predictions": statuses.count("PENDING_ENTRY"),
        "target_hits": target_hits,
        "stop_loss_hits": stop_hits,
        "no_entry_expiries": statuses.count("NO_ENTRY_EXPIRED"),
        "ambiguous_evaluations": statuses.count("AMBIGUOUS"),
        "invalid_data_evaluations": statuses.count("INVALID_DATA"),
        "win_rate_percentage": round(target_hits / completed * 100, 2)
        if completed else None,
        "target_hit_rate_percentage": round(target_hits / completed * 100, 2)
        if completed else None,
        "accuracy_by_symbol": by_symbol,
        "accuracy_by_prediction_timeframe": by_horizon,
        "accuracy_by_confidence_range": by_confidence,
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
        existing = self.repository.get_evaluation_by_prediction(
            str(request.prediction_id)
        )
        fingerprint = hashlib.sha256(
            json.dumps(
                request.model_dump(mode="json"),
                sort_keys=True,
                default=str,
            ).encode()
        ).hexdigest()
        terminal = {
            "TARGET_HIT",
            "STOP_LOSS_HIT",
            "NO_ENTRY_EXPIRED",
            "AMBIGUOUS",
            "INVALID_DATA",
            "CANCELLED",
        }
        if (
            existing
            and existing.get("request_fingerprint") == fingerprint
            and existing.get("evaluation_version") == 2
        ):
            return {**existing, "_action": "unchanged"}
        if (
            existing
            and existing.get(
                "evaluation_status", existing.get("outcome")
            ) in terminal
            and not request.allow_correction
        ):
            return {**existing, "_action": "unchanged"}

        actual_timestamp = _utc(request.actual_timestamp)
        prediction_timestamp = _utc(
            datetime.fromisoformat(prediction["analysis_timestamp"])
        )
        horizon_end = _horizon_end(
            prediction_timestamp, prediction["prediction_horizon"]
        )
        bars = []
        for bar in request.market_bars:
            dumped = _ohlc_dump(bar)
            timestamp = _utc(datetime.fromisoformat(dumped["timestamp"]))
            if prediction_timestamp < timestamp <= min(
                actual_timestamp, horizon_end
            ):
                bars.append(dumped)
        if request.actual_ohlc:
            dumped = _ohlc_dump(request.actual_ohlc)
            timestamp = _utc(datetime.fromisoformat(dumped["timestamp"]))
            if prediction_timestamp < timestamp <= min(
                actual_timestamp, horizon_end
            ):
                bars.append(dumped)
        bars.sort(key=lambda item: item["timestamp"])

        entry_price = prediction.get("entry_price") or prediction.get(
            "suggested_entry_price"
        )
        entry_condition = prediction.get("entry_condition")
        if entry_condition is None:
            if prediction["decision"] == "BUY":
                entry_condition = "CROSS_ABOVE"
            elif prediction["decision"] == "SELL":
                entry_condition = "CROSS_BELOW"
            elif prediction["decision"] == "WAIT":
                target = prediction.get("target_price")
                stop = prediction.get("stop_loss")
                if entry_price and target and stop:
                    if target > entry_price and stop < entry_price:
                        entry_condition = "AT_OR_ABOVE"
                    elif target < entry_price and stop > entry_price:
                        entry_condition = "AT_OR_BELOW"

        entry_triggered = False
        entry_timestamp = None
        actual_entry_price = None
        target_hit = False
        stop_loss_hit = False
        outcome_timestamp = None
        actual_exit_price = None
        requires_intrabar_data = request.requires_intrabar_data
        status = "INVALID_DATA"
        explanation = "Insufficient or inconsistent market data"

        if prediction.get("status") == "CANCELLED":
            status = "CANCELLED"
            explanation = "Prediction was cancelled"
        elif entry_price is None or entry_condition is None:
            status = "INVALID_DATA"
            explanation = "Entry price or explicit entry condition is missing"
        elif request.data_quality == "MISSING" or not bars:
            status = "INVALID_DATA"
            explanation = "Historical candles are unavailable"
        elif request.market_calendar_status != "TRADING_DAY":
            status = "INVALID_DATA"
            explanation = "Market calendar status is not a trading day"
        else:
            previous_close = None
            for bar in bars:
                trigger = (
                    bar["high"] >= entry_price
                    if entry_condition == "AT_OR_ABOVE"
                    else bar["low"] <= entry_price
                    if entry_condition == "AT_OR_BELOW"
                    else bar["high"] >= entry_price
                    and (
                        bar["open"] <= entry_price
                        or (previous_close is not None and previous_close < entry_price)
                    )
                    if entry_condition == "CROSS_ABOVE"
                    else bar["low"] <= entry_price
                    and (
                        bar["open"] >= entry_price
                        or (previous_close is not None and previous_close > entry_price)
                    )
                )
                if trigger:
                    entry_triggered = True
                    entry_timestamp = bar["timestamp"]
                    actual_entry_price = entry_price
                    break
                previous_close = bar["close"]

            if not entry_triggered:
                status = (
                    "NO_ENTRY_EXPIRED"
                    if actual_timestamp >= horizon_end
                    else "PENDING_ENTRY"
                )
                explanation = (
                    "Entry never triggered before expiry"
                    if status == "NO_ENTRY_EXPIRED"
                    else "Entry condition has not triggered"
                )
            else:
                status = "ENTRY_TRIGGERED"
                explanation = "Entry activated; target and stop-loss remain open"
                is_long = (
                    prediction["decision"] == "BUY"
                    or (
                        prediction["decision"] == "WAIT"
                        and entry_condition in ("CROSS_ABOVE", "AT_OR_ABOVE")
                    )
                )
                target = prediction.get("target_price")
                stop = prediction.get("stop_loss")
                if target is not None and stop is not None:
                    for bar in bars:
                        if bar["timestamp"] < entry_timestamp:
                            continue
                        target_touched = (
                            bar["high"] >= target
                            if is_long
                            else bar["low"] <= target
                        )
                        stop_touched = (
                            bar["low"] <= stop
                            if is_long
                            else bar["high"] >= stop
                        )
                        if target_touched and stop_touched:
                            status = "AMBIGUOUS"
                            target_hit = True
                            stop_loss_hit = True
                            outcome_timestamp = bar["timestamp"]
                            requires_intrabar_data = True
                            explanation = (
                                "Target and stop-loss touched in the same "
                                "post-entry candle"
                            )
                            break
                        if target_touched:
                            status = "TARGET_HIT"
                            target_hit = True
                            outcome_timestamp = bar["timestamp"]
                            actual_exit_price = target
                            explanation = "Target reached after entry"
                            break
                        if stop_touched:
                            status = "STOP_LOSS_HIT"
                            stop_loss_hit = True
                            outcome_timestamp = bar["timestamp"]
                            actual_exit_price = stop
                            explanation = "Stop-loss reached after entry"
                            break

        now = _now()
        evaluation_id = existing["evaluation_id"] if existing else str(uuid4())
        transaction_cost = (
            request.brokerage_percentage
            + request.taxes_percentage
            + request.slippage_percentage
        )
        entry = prediction.get("entry_price") or prediction.get(
            "suggested_entry_price"
        )
        actual_return = (
            round(((request.actual_price - entry) / entry * 100) - transaction_cost, 6)
            if entry and prediction["decision"] == "BUY"
            else round(((entry - request.actual_price) / entry * 100) - transaction_cost, 6)
            if entry and prediction["decision"] == "SELL"
            else None
        )
        risk = abs(entry - prediction.get("stop_loss")) if entry and prediction.get("stop_loss") else None
        risk_reward = (
            round(actual_return / risk, 6)
            if actual_return is not None and risk
            else None
        )
        reference = prediction["reference_price"]
        mfe = None
        mae = None
        if bars:
            if prediction["expected_direction"] == "UP":
                mfe = round(
                    (max(bar["high"] for bar in bars) - reference)
                    / reference * 100,
                    6,
                )
                mae = round(
                    (reference - min(bar["low"] for bar in bars))
                    / reference * 100,
                    6,
                )
            elif prediction["expected_direction"] == "DOWN":
                mfe = round(
                    (reference - min(bar["low"] for bar in bars))
                    / reference * 100,
                    6,
                )
                mae = round(
                    (max(bar["high"] for bar in bars) - reference)
                    / reference * 100,
                    6,
                )
        data = {
            "evaluation_id": evaluation_id,
            "prediction_id": str(request.prediction_id),
            "stock_id": prediction["stock_id"],
            "symbol": prediction["trading_symbol"],
            "stock_symbol": prediction["trading_symbol"],
            "evaluation_status": status,
            "entry_triggered": entry_triggered,
            "entry_timestamp": entry_timestamp,
            "actual_entry_price": actual_entry_price,
            "entry_price": actual_entry_price,
            "entry_condition": entry_condition,
            "target_price": prediction.get("target_price"),
            "stop_loss_price": prediction.get("stop_loss"),
            "stop_loss": prediction.get("stop_loss"),
            "target_hit": target_hit,
            "stop_loss_hit": stop_loss_hit,
            "outcome": status,
            "outcome_timestamp": outcome_timestamp,
            "actual_exit_price": actual_exit_price,
            "actual_price": request.actual_price,
            "actual_high": max(
                (bar["high"] for bar in bars), default=request.actual_price
            ),
            "actual_low": min(
                (bar["low"] for bar in bars), default=request.actual_price
            ),
            "evaluation_timestamp": actual_timestamp.isoformat(),
            "last_evaluated_timestamp": actual_timestamp.isoformat(),
            "data_source": request.data_source,
            "data_quality": request.data_quality,
            "requires_intrabar_data": requires_intrabar_data,
            "evaluation_version": 2,
            "request_fingerprint": fingerprint,
            "prediction_timestamp": prediction["analysis_timestamp"],
            "actual_timestamp": actual_timestamp.isoformat(),
            "prediction_horizon": prediction["prediction_horizon"],
            "confidence_score": prediction.get("confidence_score"),
            "market_bars": bars,
            "successful": True if status == "TARGET_HIT" else False
            if status == "STOP_LOSS_HIT" else None,
            "actual_return_percentage": actual_return,
            "hypothetical_trading_return_percentage": actual_return,
            "risk_reward_achieved": risk_reward,
            "transaction_cost_percentage": transaction_cost,
            "maximum_favourable_excursion_percentage": mfe,
            "maximum_adverse_excursion_percentage": mae,
            "evaluation_method": "ENTRY_FIRST_OHLC",
            "prediction_outcome": status,
            "direction_correct": None,
            "directional_accuracy": None,
            "hit_ordering_reliable": status != "AMBIGUOUS",
            "insufficient_data_reasons": request.data_quality_notes,
            "market_calendar_status": request.market_calendar_status,
            "reasoning": (
                f"{prediction.get('reasoning', '')} Evaluation: {explanation}"
            ).strip(),
            "created_at": existing["created_at"] if existing else now,
            "updated_at": now,
        }
        if not bars:
            data["insufficient_data_reasons"].insert(
                0, "No intraday market bars were supplied"
            )
        if status in ("ENTRY_TRIGGERED", "PENDING_ENTRY"):
            data["actual_exit_price"] = request.actual_price
        data["actual_direction"] = _actual_direction(
            request.actual_price, prediction["reference_price"]
        )
        if existing:
            self.repository.save_evaluation_history(
                {
                    "history_id": str(uuid4()),
                    "prediction_id": str(request.prediction_id),
                    "evaluation_id": evaluation_id,
                    "previous_evaluation": existing,
                    "corrected_evaluation": data,
                    "correction_requested": request.allow_correction,
                    "created_at": now,
                }
            )
        try:
            saved = self.repository.save_evaluation(
                data, request.idempotency_key
            )
        except ConflictError as exc:
            raise DuplicateError(str(exc)) from exc
        LOGGER.info(
            "prediction_evaluation prediction_id=%s status=%s "
            "entry_triggered=%s entry_timestamp=%s outcome_timestamp=%s "
            "action=%s",
            request.prediction_id,
            status,
            entry_triggered,
            entry_timestamp,
            outcome_timestamp,
            "updated" if existing else "created",
        )
        return {**saved, "_action": "updated" if existing else "created"}

    def evaluate_prediction(self, request: EvaluationInput) -> dict[str, Any]:
        created = self._evaluate(request)
        action = created.pop("_action")
        return {
            "success": True,
            "evaluation": _jsonable(created),
            "action": action,
        }

    def get_evaluation_history(
        self, request: EvaluationHistoryInput
    ) -> dict[str, Any]:
        _prediction_or_raise(
            self.repository, str(request.prediction_id)
        )
        history = self.repository.list_evaluation_history(
            str(request.prediction_id)
        )
        return {
            "success": True,
            "history": _jsonable(history),
            "count": len(history),
        }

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
