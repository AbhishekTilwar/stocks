from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.models import EvaluationFilterInput
from app.repository import Repository


TERMINAL_OUTCOMES = {
    "TARGET_HIT",
    "STOP_LOSS_HIT",
    "DIRECTION_CORRECT",
    "DIRECTION_WRONG",
    "EXPIRED",
    "INVALIDATED",
}


def _utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc)


def _all_pages(fetch, **filters):
    cursor = None
    records = []
    while True:
        page, cursor = fetch(**filters, limit=500, cursor=cursor)
        records.extend(page)
        if cursor is None:
            return records


def _metrics(evaluations: list[dict[str, Any]]) -> dict[str, Any]:
    terminal = [
        item
        for item in evaluations
        if item.get("outcome") in TERMINAL_OUTCOMES
    ]
    direction_results = [
        item
        for item in evaluations
        if item.get("direction_correct") is not None
    ]
    target_hits = [
        item for item in evaluations if item.get("target_hit") is True
    ]
    stop_hits = [
        item for item in evaluations if item.get("stop_loss_hit") is True
    ]
    returns = [
        item["actual_return_percentage"]
        for item in evaluations
        if item.get("actual_return_percentage") is not None
    ]
    risk_rewards = [
        item["risk_reward_achieved"]
        for item in evaluations
        if item.get("risk_reward_achieved") is not None
    ]
    outcome_counts = {
        outcome: sum(
            1 for item in evaluations if item.get("outcome") == outcome
        )
        for outcome in (
            "TARGET_HIT",
            "STOP_LOSS_HIT",
            "DIRECTION_CORRECT",
            "DIRECTION_WRONG",
            "EXPIRED",
            "OPEN",
            "AMBIGUOUS",
            "INVALIDATED",
        )
    }
    direction_correct = sum(
        1 for item in direction_results if item["direction_correct"]
    )
    return {
        "total_evaluations": len(evaluations),
        "overall_evaluated_predictions": len(terminal),
        "open_predictions": outcome_counts["OPEN"],
        "ambiguous_predictions": outcome_counts["AMBIGUOUS"],
        "successful_targets": outcome_counts["TARGET_HIT"],
        "stop_loss_hits": outcome_counts["STOP_LOSS_HIT"],
        "target_achievement_rate_percentage": round(
            len(target_hits) / len(terminal) * 100, 2
        )
        if terminal
        else None,
        "stop_loss_rate_percentage": round(
            len(stop_hits) / len(terminal) * 100, 2
        )
        if terminal
        else None,
        "directional_accuracy_percentage": round(
            direction_correct / len(direction_results) * 100, 2
        )
        if direction_results
        else None,
        "expiry_rate_percentage": round(
            outcome_counts["EXPIRED"] / len(terminal) * 100, 2
        )
        if terminal
        else None,
        "average_hypothetical_return_percentage": round(
            sum(returns) / len(returns), 6
        )
        if returns
        else None,
        "average_risk_reward_achieved": round(
            sum(risk_rewards) / len(risk_rewards), 6
        )
        if risk_rewards
        else None,
        "outcome_distribution": outcome_counts,
    }


def _confidence_band(score: float | None) -> str:
    if score is None:
        return "Unknown"
    if score < 40:
        return "0-39"
    if score < 60:
        return "40-59"
    if score < 80:
        return "60-79"
    return "80-100"


def _monthly_trend(evaluations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for evaluation in evaluations:
        timestamp = evaluation.get("evaluation_timestamp")
        if not timestamp:
            continue
        month = timestamp[0:7]
        grouped.setdefault(month, []).append(evaluation)
    trend = []
    for month in sorted(grouped):
        metrics = _metrics(grouped[month])
        trend.append(
            {
                "month": month,
                "directional_accuracy_percentage": metrics[
                    "directional_accuracy_percentage"
                ],
                "target_achievement_rate_percentage": metrics[
                    "target_achievement_rate_percentage"
                ],
                "evaluations": len(grouped[month]),
            }
        )
    return trend


def _confidence_bands(
    evaluations: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for evaluation in evaluations:
        band = _confidence_band(evaluation.get("confidence_score"))
        grouped.setdefault(band, []).append(evaluation)
    result = []
    for band in ("0-39", "40-59", "60-79", "80-100", "Unknown"):
        if band not in grouped:
            continue
        metrics = _metrics(grouped[band])
        result.append(
            {
                "confidence_range": band,
                "directional_accuracy_percentage": metrics[
                    "directional_accuracy_percentage"
                ],
                "target_achievement_rate_percentage": metrics[
                    "target_achievement_rate_percentage"
                ],
                "evaluations": len(grouped[band]),
            }
        )
    return result


def _normalise_evaluation(
    evaluation: dict[str, Any],
    prediction: dict[str, Any] | None,
) -> dict[str, Any]:
    normalised = dict(evaluation)
    prediction = prediction or {}
    target_hit = normalised.get("target_hit")
    stop_loss_hit = normalised.get("stop_loss_hit")
    old_outcome = normalised.get("prediction_outcome")
    directional_accuracy = normalised.get("directional_accuracy")

    if normalised.get("outcome") is None:
        if target_hit:
            normalised["outcome"] = "TARGET_HIT"
        elif stop_loss_hit:
            normalised["outcome"] = "STOP_LOSS_HIT"
        elif old_outcome == "CORRECT":
            normalised["outcome"] = "DIRECTION_CORRECT"
        elif old_outcome == "INCORRECT":
            normalised["outcome"] = "DIRECTION_WRONG"
        elif old_outcome == "PARTIAL":
            normalised["outcome"] = (
                "DIRECTION_CORRECT"
                if directional_accuracy
                else "DIRECTION_WRONG"
            )
        elif old_outcome == "NEUTRAL":
            normalised["outcome"] = "AMBIGUOUS"
        else:
            normalised["outcome"] = "OPEN"

    outcome = normalised["outcome"]
    if normalised.get("successful") is None:
        normalised["successful"] = (
            True
            if outcome in ("TARGET_HIT", "DIRECTION_CORRECT")
            else False
            if outcome in ("STOP_LOSS_HIT", "DIRECTION_WRONG", "INVALIDATED")
            else None
        )
    if normalised.get("direction_correct") is None:
        normalised["direction_correct"] = (
            directional_accuracy
            if outcome not in ("OPEN", "AMBIGUOUS", "EXPIRED")
            else None
        )

    normalised.setdefault(
        "stock_symbol", prediction.get("trading_symbol", "Unknown")
    )
    normalised.setdefault(
        "prediction_timestamp", prediction.get("analysis_timestamp")
    )
    normalised.setdefault(
        "evaluation_timestamp",
        normalised.get("actual_timestamp"),
    )
    normalised.setdefault(
        "prediction_horizon", prediction.get("prediction_horizon")
    )
    normalised.setdefault(
        "reference_price", prediction.get("reference_price")
    )
    normalised.setdefault(
        "predicted_direction", prediction.get("expected_direction")
    )
    normalised.setdefault("decision", prediction.get("decision"))
    normalised.setdefault(
        "entry_price", prediction.get("suggested_entry_price")
    )
    normalised.setdefault("target_price", prediction.get("target_price"))
    normalised.setdefault("stop_loss", prediction.get("stop_loss"))
    normalised.setdefault(
        "confidence_score", prediction.get("confidence_score")
    )
    normalised.setdefault(
        "reasoning", prediction.get("reasoning", "")
    )

    actual = normalised.get("actual_price")
    reference = normalised.get("reference_price")
    if normalised.get("actual_direction") is None and actual and reference:
        movement = (actual - reference) / reference * 100
        normalised["actual_direction"] = (
            "SIDEWAYS"
            if abs(movement) <= 1
            else "UP"
            if actual > reference
            else "DOWN"
        )
    normalised.setdefault("actual_high", actual)
    normalised.setdefault("actual_low", actual)
    normalised.setdefault("actual_exit_price", actual)

    if normalised.get("actual_return_percentage") is None:
        normalised["actual_return_percentage"] = (
            normalised.get("hypothetical_trading_return_percentage")
            if normalised.get("hypothetical_trading_return_percentage")
            is not None
            else normalised.get("hypothetical_short_return_percentage")
            if normalised.get("hypothetical_short_return_percentage")
            is not None
            else normalised.get("percentage_price_movement")
        )
    entry = normalised.get("entry_price")
    stop = normalised.get("stop_loss")
    actual_return = normalised.get("actual_return_percentage")
    risk = abs(entry - stop) if entry and stop else None
    normalised.setdefault(
        "risk_reward_achieved",
        round(actual_return / risk, 6)
        if actual_return is not None and risk
        else None,
    )
    normalised.setdefault(
        "evaluation_method", normalised.get("data_quality", "LEGACY")
    )
    normalised.setdefault("market_bars", [])
    return normalised


class DashboardService:
    def __init__(self, repository: Repository) -> None:
        self.repository = repository

    def _evaluations(self) -> list[dict[str, Any]]:
        predictions = {
            item["prediction_id"]: item for item in self._predictions()
        }
        evaluations = _all_pages(self.repository.list_evaluations)
        return [
            _normalise_evaluation(
                item,
                predictions.get(item.get("prediction_id")),
            )
            for item in evaluations
        ]

    def _predictions(self) -> list[dict[str, Any]]:
        return _all_pages(self.repository.list_predictions)

    def list_evaluations(
        self, request: EvaluationFilterInput
    ) -> dict[str, Any]:
        evaluations = self._evaluations()
        date_from = (
            _utc(request.date_from).isoformat() if request.date_from else None
        )
        date_to = (
            _utc(request.date_to).isoformat() if request.date_to else None
        )
        filtered = [
            item
            for item in evaluations
            if (
                not request.stock
                or request.stock.casefold()
                in item.get("stock_symbol", "").casefold()
                or request.stock.casefold()
                in item.get("stock_id", "").casefold()
            )
            and (
                not date_from
                or item.get("evaluation_timestamp", "") >= date_from
            )
            and (
                not date_to
                or item.get("evaluation_timestamp", "") <= date_to
            )
            and (
                not request.outcome
                or item.get("outcome") == request.outcome
            )
            and (
                not request.prediction_horizon
                or item.get("prediction_horizon")
                == request.prediction_horizon
            )
            and (
                not request.decision
                or item.get("decision") == request.decision
            )
        ]
        filtered.sort(
            key=lambda item: item.get("evaluation_timestamp", ""),
            reverse=True,
        )
        offset = int(request.cursor) if request.cursor else 0
        page = filtered[offset : offset + request.limit]
        next_cursor = (
            str(offset + request.limit)
            if offset + request.limit < len(filtered)
            else None
        )
        return {
            "success": True,
            "evaluations": page,
            "count": len(page),
            "next_cursor": next_cursor,
        }

    def get_evaluation(self, prediction_id: str) -> dict[str, Any]:
        evaluations = [
            item
            for item in self._evaluations()
            if item.get("prediction_id") == prediction_id
        ]
        evaluations.sort(
            key=lambda item: item.get("evaluation_timestamp", ""),
            reverse=True,
        )
        if not evaluations:
            return {
                "success": False,
                "error": {
                    "code": "EVALUATION_NOT_FOUND",
                    "message": "No evaluation exists for this prediction",
                },
            }
        return {
            "success": True,
            "evaluation": evaluations[0],
            "timeline": evaluations,
        }

    def summary(self) -> dict[str, Any]:
        predictions = self._predictions()
        evaluations = self._evaluations()
        metrics = _metrics(evaluations)
        metrics.update(
            {
                "total_predictions": len(predictions),
                "open_prediction_count": sum(
                    1
                    for item in predictions
                    if item.get("status") == "OPEN"
                ),
            }
        )
        return {"success": True, "summary": metrics}

    def accuracy(self) -> dict[str, Any]:
        evaluations = self._evaluations()
        metrics = _metrics(evaluations)
        metrics.update(
            {
                "monthly_trend": _monthly_trend(evaluations),
                "confidence_bands": _confidence_bands(evaluations),
            }
        )
        return {"success": True, "accuracy": metrics}

    def stock_performance(self) -> dict[str, Any]:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for evaluation in self._evaluations():
            symbol = evaluation.get("stock_symbol") or "Unknown"
            grouped.setdefault(symbol, []).append(evaluation)
        performance = [
            {
                "stock_symbol": symbol,
                "stock_id": items[0].get("stock_id"),
                **_metrics(items),
            }
            for symbol, items in sorted(grouped.items())
        ]
        return {"success": True, "stock_performance": performance}

    def horizon_performance(self) -> dict[str, Any]:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for evaluation in self._evaluations():
            horizon = evaluation.get("prediction_horizon") or "Unknown"
            grouped.setdefault(horizon, []).append(evaluation)
        performance = [
            {
                "prediction_horizon": horizon,
                **_metrics(items),
            }
            for horizon, items in sorted(grouped.items())
        ]
        return {"success": True, "horizon_performance": performance}

    def recent_predictions(self) -> dict[str, Any]:
        predictions = self._predictions()
        evaluations = self._evaluations()
        latest_evaluations: dict[str, dict[str, Any]] = {}
        for evaluation in evaluations:
            prediction_id = evaluation.get("prediction_id")
            if prediction_id and (
                prediction_id not in latest_evaluations
                or evaluation.get("evaluation_timestamp", "")
                > latest_evaluations[prediction_id].get(
                    "evaluation_timestamp", ""
                )
            ):
                latest_evaluations[prediction_id] = evaluation

        predictions.sort(
            key=lambda item: item.get("analysis_timestamp", ""),
            reverse=True,
        )
        recent = []
        now = datetime.now(timezone.utc)
        snapshot_cache: dict[str, float | None] = {}
        stock_cache: dict[str, bool] = {}
        for prediction in predictions:
            evaluation = latest_evaluations.get(prediction["prediction_id"])
            stock_id = prediction["stock_id"]
            if stock_id not in stock_cache:
                stock = self.repository.get_stock(stock_id)
                stock_cache[stock_id] = (
                    bool(stock.get("enabled", True)) if stock else True
                )
            if stock_id not in snapshot_cache:
                snapshots, _ = self.repository.list_snapshots(
                    stock_id, 1, None
                )
                snapshot_cache[stock_id] = (
                    snapshots[0].get("price") if snapshots else None
                )
            current_price = (
                evaluation.get("actual_price")
                if evaluation
                else snapshot_cache[stock_id]
            )
            target = prediction.get("target_price")
            stop = prediction.get("stop_loss")
            entry = prediction.get("suggested_entry_price")
            direction = prediction.get("expected_direction")
            horizon_days = {
                "1 day": 1,
                "1 week": 7,
                "1 month": 30,
            }.get(prediction["prediction_horizon"], 0)
            analysis_timestamp = datetime.fromisoformat(
                prediction["analysis_timestamp"]
            ).astimezone(timezone.utc)
            remaining_horizon_days = max(
                0,
                round(
                    (
                        analysis_timestamp
                        + timedelta(days=horizon_days)
                        - now
                    ).total_seconds()
                    / 86400,
                    2,
                ),
            )
            recent.append(
                {
                    "prediction": prediction,
                    "evaluation": evaluation,
                    "current_price": current_price,
                    "distance_to_target_percentage": (
                        round(
                            (
                                (target - current_price)
                                if direction != "DOWN"
                                else (current_price - target)
                            )
                            / current_price
                            * 100,
                            6,
                        )
                        if current_price and target
                        else None
                    ),
                    "distance_to_stop_loss_percentage": (
                        round(
                            (
                                (current_price - stop)
                                if direction != "DOWN"
                                else (stop - current_price)
                            )
                            / current_price
                            * 100,
                            6,
                        )
                        if current_price and stop
                        else None
                    ),
                    "prediction_age_days": round(
                        (
                            now
                            - datetime.fromisoformat(
                                prediction["analysis_timestamp"]
                            ).astimezone(timezone.utc)
                        ).total_seconds()
                        / 86400,
                        2,
                    ),
                    "remaining_horizon_days": remaining_horizon_days,
                    "entry_price": entry,
                    "monitoring_enabled": stock_cache[stock_id],
                }
            )
        return {"success": True, "recent_predictions": recent}
