from datetime import date, datetime, timezone
import pytest

from app.models import (
    EvaluationInput,
    OHLC,
    PredictionCreate,
    PredictionHistoryInput,
    PredictionReference,
    ReassessmentCreate,
    StockCreate,
    StockReference,
)
from app.repository import MemoryRepository
from app.services import (
    DuplicateError,
    StockAnalysisService,
)


def utc_timestamp(hour: int) -> datetime:
    return datetime(2026, 1, 5, hour, tzinfo=timezone.utc)


def add_swiggy(service: StockAnalysisService) -> str:
    created = service.add_stock(
        StockCreate(
            trading_symbol="SWIGGY",
            company_name="Swiggy Limited",
            exchange="NSE",
            sector="Consumer Services",
            enabled=True,
        )
    )
    return created["stock"]["stock_id"]


def prediction_request(
    stock_id: str,
    *,
    idempotency_key: str | None = None,
    amends_prediction_id: str | None = None,
) -> PredictionCreate:
    return PredictionCreate(
        stock_id=stock_id,
        analysis_date=date(2026, 1, 5),
        analysis_timestamp=utc_timestamp(3),
        analysis_session="morning",
        reference_price=100,
        decision="BUY",
        suggested_entry_price=100,
        target_price=120,
        stop_loss=90,
        expected_direction="UP",
        confidence_score=75,
        reasoning="Momentum is improving",
        technical_indicators={"rsi": 55},
        market_conditions={"trend": "positive"},
        news_context={},
        risk_factors=["Market volatility"],
        invalidation_conditions=["Price closes below 90"],
        prediction_horizon="1 day",
        expected_return_percentage=20,
        idempotency_key=idempotency_key,
        amends_prediction_id=amends_prediction_id,
        amendment_reason="Corrected target"
        if amends_prediction_id
        else None,
    )


def test_add_duplicate_soft_delete_and_reenable() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock_id = add_swiggy(service)

    with pytest.raises(DuplicateError):
        add_swiggy(service)

    removed = service.remove_stock(StockReference(stock_id=stock_id))
    assert removed["stock"]["enabled"] is False
    assert removed["stock"]["deleted_at"] is not None

    enabled = service.set_stock_enabled(
        StockReference(stock_id=stock_id), enabled=True
    )
    assert enabled["stock"]["enabled"] is True
    assert enabled["stock"]["deleted_at"] is None


def test_prediction_immutability_amendment_and_idempotency() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock_id = add_swiggy(service)
    first = service.save_prediction(
        prediction_request(stock_id, idempotency_key="prediction-key")
    )
    first_id = first["prediction"]["prediction_id"]

    retry = service.save_prediction(
        prediction_request(stock_id, idempotency_key="prediction-key")
    )
    assert retry["prediction"]["prediction_id"] == first_id

    amended = service.save_prediction(
        prediction_request(
            stock_id,
            amends_prediction_id=first_id,
        )
    )
    assert amended["prediction"]["amends_prediction_id"] == first_id
    assert amended["prediction"]["version"] == 2
    original = service.get_prediction(PredictionReference(prediction_id=first_id))
    assert original["prediction"]["version"] == 1


def test_reassessment_links_to_original() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock_id = add_swiggy(service)
    prediction = service.save_prediction(prediction_request(stock_id))
    prediction_id = prediction["prediction"]["prediction_id"]

    reassessment = service.save_midday_reassessment(
        ReassessmentCreate(
            original_prediction_id=prediction_id,
            reassessment_timestamp=utc_timestamp(7),
            current_market_price=105,
            updated_decision="BUY",
            prediction_status="STRENGTHENED",
            reasoning="Volume confirms the move",
        )
    )
    assert reassessment["reassessment"]["stock_id"] == stock_id
    assert reassessment["reassessment"]["morning_reference_price"] == 100
    assert reassessment["reassessment"]["price_change_percentage"] == 5


def test_evaluation_calculates_direction_and_excursions() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock_id = add_swiggy(service)
    prediction = service.save_prediction(prediction_request(stock_id))
    prediction_id = prediction["prediction"]["prediction_id"]
    bar = OHLC(
        timestamp=utc_timestamp(8),
        open=100,
        high=115,
        low=95,
        close=110,
        volume=1000,
    )

    evaluation = service.evaluate_prediction(
        EvaluationInput(
            prediction_id=prediction_id,
            actual_price=110,
            actual_timestamp=utc_timestamp(8),
            market_bars=[bar],
            market_calendar_status="TRADING_DAY",
            brokerage_percentage=0.1,
            taxes_percentage=0.1,
            slippage_percentage=0.1,
        )
    )
    result = evaluation["evaluation"]
    assert result["directional_accuracy"] is None
    assert result["direction_correct"] is None
    assert result["outcome"] == "ENTRY_TRIGGERED"
    assert result["successful"] is None
    assert result["prediction_outcome"] == "ENTRY_TRIGGERED"
    assert result["target_hit"] is False
    assert result["stop_loss_hit"] is False
    assert result["maximum_favourable_excursion_percentage"] == 15
    assert result["maximum_adverse_excursion_percentage"] == 5
    assert result["prediction_outcome"] == "ENTRY_TRIGGERED"
    assert result["hypothetical_trading_return_percentage"] == 9.7
    assert result["actual_return_percentage"] == 9.7
    assert result["risk_reward_achieved"] == 0.97
    assert result["actual_direction"] == "UP"
    assert result["actual_exit_price"] == 110


def test_missing_market_bars_is_explicitly_neutral() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock_id = add_swiggy(service)
    prediction = service.save_prediction(prediction_request(stock_id))

    evaluation = service.evaluate_prediction(
        EvaluationInput(
            prediction_id=prediction["prediction"]["prediction_id"],
            actual_price=110,
            actual_timestamp=utc_timestamp(8),
            market_calendar_status="TRADING_DAY",
        )
    )
    result = evaluation["evaluation"]
    assert result["prediction_outcome"] == "INVALID_DATA"
    assert result["outcome"] == "INVALID_DATA"
    assert result["successful"] is None
    assert result["target_hit"] is False
    assert result["stop_loss_hit"] is False
    assert "No intraday market bars were supplied" in result[
        "insufficient_data_reasons"
    ]


def test_missing_data_at_horizon_end_is_expired() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock_id = add_swiggy(service)
    prediction = service.save_prediction(prediction_request(stock_id))
    evaluation = service.evaluate_prediction(
        EvaluationInput(
            prediction_id=prediction["prediction"]["prediction_id"],
            actual_price=110,
            actual_timestamp=datetime(
                2026, 1, 6, 3, tzinfo=timezone.utc
            ),
            market_calendar_status="TRADING_DAY",
        )
    )
    result = evaluation["evaluation"]
    assert result["outcome"] == "INVALID_DATA"
    assert result["successful"] is None
    assert result["direction_correct"] is None


def test_target_reached_before_stop_loss() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock_id = add_swiggy(service)
    prediction = service.save_prediction(prediction_request(stock_id))
    bars = [
        OHLC(
            timestamp=datetime(2026, 1, 5, 10, tzinfo=timezone.utc),
            open=100,
            high=120,
            low=100,
            close=120,
            volume=1000,
        ),
        OHLC(
            timestamp=datetime(2026, 1, 5, 11, tzinfo=timezone.utc),
            open=100,
            high=110,
            low=90,
            close=110,
            volume=1000,
        ),
    ]
    evaluation = service.evaluate_prediction(
        EvaluationInput(
            prediction_id=prediction["prediction"]["prediction_id"],
            actual_price=110,
            actual_timestamp=datetime(2026, 1, 6, 3, tzinfo=timezone.utc),
            market_bars=bars,
            market_calendar_status="TRADING_DAY",
        )
    )
    result = evaluation["evaluation"]
    assert result["outcome"] == "TARGET_HIT"
    assert result["successful"] is True
    assert result["target_hit"] is True
    assert result["stop_loss_hit"] is False
    assert result["hit_ordering_reliable"] is True
    assert result["actual_exit_price"] == 120


def test_stop_loss_reached_before_target() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock_id = add_swiggy(service)
    prediction = service.save_prediction(prediction_request(stock_id))
    bars = [
        OHLC(
            timestamp=datetime(2026, 1, 5, 10, tzinfo=timezone.utc),
            open=100,
            high=110,
            low=90,
            close=90,
            volume=1000,
        ),
        OHLC(
            timestamp=datetime(2026, 1, 5, 11, tzinfo=timezone.utc),
            open=100,
            high=120,
            low=100,
            close=110,
            volume=1000,
        ),
    ]
    evaluation = service.evaluate_prediction(
        EvaluationInput(
            prediction_id=prediction["prediction"]["prediction_id"],
            actual_price=110,
            actual_timestamp=datetime(2026, 1, 6, 3, tzinfo=timezone.utc),
            market_bars=bars,
            market_calendar_status="TRADING_DAY",
        )
    )
    result = evaluation["evaluation"]
    assert result["outcome"] == "STOP_LOSS_HIT"
    assert result["successful"] is False
    assert result["actual_exit_price"] == 90


def test_same_candle_target_and_stop_is_ambiguous() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock_id = add_swiggy(service)
    prediction = service.save_prediction(prediction_request(stock_id))
    bar = OHLC(
        timestamp=datetime(2026, 1, 5, 10, tzinfo=timezone.utc),
        open=100,
        high=120,
        low=90,
        close=110,
        volume=1000,
    )
    evaluation = service.evaluate_prediction(
        EvaluationInput(
            prediction_id=prediction["prediction"]["prediction_id"],
            actual_price=110,
            actual_timestamp=datetime(2026, 1, 6, 3, tzinfo=timezone.utc),
            market_bars=[bar],
            market_calendar_status="TRADING_DAY",
        )
    )
    result = evaluation["evaluation"]
    assert result["outcome"] == "AMBIGUOUS"
    assert result["target_hit"] is True
    assert result["stop_loss_hit"] is True
    assert result["hit_ordering_reliable"] is False
    assert result["successful"] is None


def test_expired_direction_wrong_is_not_a_target_result() -> None:
    service = StockAnalysisService(MemoryRepository())
    stock_id = add_swiggy(service)
    prediction = service.save_prediction(prediction_request(stock_id))
    bar = OHLC(
        timestamp=datetime(2026, 1, 5, 10, tzinfo=timezone.utc),
        open=100,
        high=110,
        low=91,
        close=95,
        volume=1000,
    )
    evaluation = service.evaluate_prediction(
        EvaluationInput(
            prediction_id=prediction["prediction"]["prediction_id"],
            actual_price=90,
            actual_timestamp=datetime(2026, 1, 6, 3, tzinfo=timezone.utc),
            market_bars=[bar],
            market_calendar_status="TRADING_DAY",
        )
    )
    result = evaluation["evaluation"]
    assert result["outcome"] == "ENTRY_TRIGGERED"
    assert result["successful"] is None
    assert result["direction_correct"] is None


def test_multiple_stocks_and_prediction_horizons() -> None:
    service = StockAnalysisService(MemoryRepository())
    swiggy_id = add_swiggy(service)
    tcs = service.add_stock(
        StockCreate(
            trading_symbol="TCS",
            company_name="Tata Consultancy Services",
            exchange="NSE",
            sector="Information Technology",
        )
    )
    tcs_id = tcs["stock"]["stock_id"]

    service.save_prediction(prediction_request(swiggy_id))
    week_request = PredictionCreate.model_validate(
        {
            **prediction_request(tcs_id).model_dump(),
            "prediction_horizon": "1 week",
        }
    )
    service.save_prediction(week_request)

    swiggy_history = service.get_predictions_by_stock(
        PredictionHistoryInput(stock_id=swiggy_id)
    )
    tcs_history = service.get_predictions_by_stock(
        PredictionHistoryInput(stock_id=tcs_id)
    )
    assert len(swiggy_history["predictions"]) == 1
    assert len(tcs_history["predictions"]) == 1
    assert tcs_history["predictions"][0]["prediction_horizon"] == "1 week"
