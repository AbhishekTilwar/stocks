from datetime import date, datetime, timezone

from app.models import (
    EvaluationHistoryInput,
    EvaluationInput,
    OHLC,
    PredictionCreate,
    StockCreate,
)
from app.repository import MemoryRepository
from app.services import StockAnalysisService


def timestamp(hour: int) -> datetime:
    return datetime(2026, 1, 5, hour, tzinfo=timezone.utc)


def create_prediction(
    service: StockAnalysisService,
    *,
    decision: str = "BUY",
    entry_price: float = 100,
    entry_condition: str = "CROSS_ABOVE",
    target: float = 120,
    stop: float = 90,
) -> str:
    stock = service.add_stock(
        StockCreate(
            trading_symbol="TEST",
            company_name="Test Limited",
            exchange="NSE",
            sector="Test",
        )
    )
    prediction = service.save_prediction(
        PredictionCreate(
            stock_id=stock["stock"]["stock_id"],
            analysis_date=date(2026, 1, 5),
            analysis_timestamp=timestamp(3),
            analysis_session="morning",
            reference_price=100,
            decision=decision,
            suggested_entry_price=entry_price,
            entry_price=entry_price,
            entry_condition=entry_condition,
            target_price=target,
            stop_loss=stop,
            expected_direction="UP" if decision == "BUY" else "DOWN",
            confidence_score=75,
            reasoning="Test",
            prediction_horizon="1 day",
        )
    )
    return prediction["prediction"]["prediction_id"]


def evaluate(
    service: StockAnalysisService,
    prediction_id: str,
    bars: list[OHLC],
    *,
    actual_timestamp: datetime | None = None,
    allow_correction: bool = False,
):
    return service.evaluate_prediction(
        EvaluationInput(
            prediction_id=prediction_id,
            actual_price=bars[-1].close if bars else 100,
            actual_timestamp=actual_timestamp or timestamp(12),
            market_bars=bars,
            market_calendar_status="TRADING_DAY",
            allow_correction=allow_correction,
        )
    )


def bar(hour: int, high: float, low: float, close: float) -> OHLC:
    return OHLC(
        timestamp=timestamp(hour),
        open=(high + low) / 2,
        high=high,
        low=low,
        close=close,
        volume=1000,
    )


def test_target_touched_before_entry_remains_pending() -> None:
    service = StockAnalysisService(MemoryRepository())
    prediction_id = create_prediction(
        service, entry_price=130, target=120, stop=90
    )
    result = evaluate(service, prediction_id, [bar(10, 120, 105, 110)])
    assert result["evaluation"]["outcome"] == "PENDING_ENTRY"


def test_stop_touched_before_entry_remains_pending() -> None:
    service = StockAnalysisService(MemoryRepository())
    prediction_id = create_prediction(
        service, entry_price=110, target=120, stop=90
    )
    result = evaluate(service, prediction_id, [bar(10, 105, 90, 100)])
    assert result["evaluation"]["outcome"] == "PENDING_ENTRY"


def test_entry_then_target_is_target_hit() -> None:
    service = StockAnalysisService(MemoryRepository())
    prediction_id = create_prediction(service)
    result = evaluate(
        service,
        prediction_id,
        [bar(10, 105, 95, 100), bar(11, 120, 105, 120)],
    )
    assert result["evaluation"]["outcome"] == "TARGET_HIT"
    assert result["evaluation"]["entry_triggered"] is True


def test_entry_then_stop_is_stop_loss_hit_for_short() -> None:
    service = StockAnalysisService(MemoryRepository())
    prediction_id = create_prediction(
        service,
        decision="SELL",
        entry_price=100,
        entry_condition="CROSS_BELOW",
        target=90,
        stop=110,
    )
    result = evaluate(
        service,
        prediction_id,
        [bar(10, 105, 95, 100), bar(11, 110, 100, 110)],
    )
    assert result["evaluation"]["outcome"] == "STOP_LOSS_HIT"


def test_same_post_entry_candle_is_ambiguous() -> None:
    service = StockAnalysisService(MemoryRepository())
    prediction_id = create_prediction(service)
    result = evaluate(
        service,
        prediction_id,
        [bar(10, 105, 95, 100), bar(11, 120, 90, 105)],
    )
    evaluation = result["evaluation"]
    assert evaluation["outcome"] == "AMBIGUOUS"
    assert evaluation["requires_intrabar_data"] is True


def test_target_before_entry_and_stop_after_entry() -> None:
    service = StockAnalysisService(MemoryRepository())
    prediction_id = create_prediction(
        service,
        entry_price=100,
        entry_condition="AT_OR_BELOW",
        target=120,
        stop=90,
    )
    result = evaluate(
        service,
        prediction_id,
        [bar(10, 120, 105, 110), bar(11, 105, 90, 95)],
    )
    assert result["evaluation"]["outcome"] == "STOP_LOSS_HIT"


def test_entry_triggered_without_levels_is_entry_triggered() -> None:
    service = StockAnalysisService(MemoryRepository())
    prediction_id = create_prediction(service)
    result = evaluate(service, prediction_id, [bar(10, 105, 95, 100)])
    assert result["evaluation"]["outcome"] == "ENTRY_TRIGGERED"


def test_no_entry_before_expiry_is_no_entry_expired() -> None:
    service = StockAnalysisService(MemoryRepository())
    prediction_id = create_prediction(
        service, entry_price=110, target=120, stop=90
    )
    result = evaluate(
        service,
        prediction_id,
        [bar(10, 105, 95, 100)],
        actual_timestamp=datetime(2026, 1, 6, 3, tzinfo=timezone.utc),
    )
    assert result["evaluation"]["outcome"] == "NO_ENTRY_EXPIRED"


def test_repeat_evaluation_is_unchanged() -> None:
    service = StockAnalysisService(MemoryRepository())
    prediction_id = create_prediction(service)
    bars = [bar(10, 105, 95, 100)]
    first = evaluate(service, prediction_id, bars)
    second = evaluate(service, prediction_id, bars)
    assert first["action"] == "created"
    assert second["action"] == "unchanged"


def test_correction_with_better_data_audits_previous_result() -> None:
    service = StockAnalysisService(MemoryRepository())
    prediction_id = create_prediction(service)
    first = evaluate(service, prediction_id, [bar(10, 105, 95, 100)])
    corrected = evaluate(
        service,
        prediction_id,
        [bar(10, 105, 95, 100), bar(11, 120, 105, 120)],
        allow_correction=True,
    )
    history = service.get_evaluation_history(
        EvaluationHistoryInput(prediction_id=prediction_id)
    )
    assert first["evaluation"]["outcome"] == "ENTRY_TRIGGERED"
    assert corrected["evaluation"]["outcome"] == "TARGET_HIT"
    assert corrected["action"] == "updated"
    assert history["count"] == 1
