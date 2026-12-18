from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Exchange = Literal["NSE", "BSE"]
Decision = Literal["BUY", "SELL", "HOLD", "WAIT"]
Direction = Literal["UP", "DOWN", "SIDEWAYS"]
Session = Literal["morning", "midday", "closing"]
Horizon = Literal["1 day", "1 week", "1 month"]
PredictionStatus = Literal["OPEN", "EVALUATED", "EXPIRED"]
ReassessmentStatus = Literal["VALID", "STRENGTHENED", "WEAKENED", "INVALIDATED"]
EvaluationOutcome = Literal[
    "PENDING_ENTRY",
    "ENTRY_TRIGGERED",
    "TARGET_HIT",
    "STOP_LOSS_HIT",
    "NO_ENTRY_EXPIRED",
    "INVALID_DATA",
    "CANCELLED",
    "DIRECTION_CORRECT",
    "DIRECTION_WRONG",
    "EXPIRED",
    "OPEN",
    "AMBIGUOUS",
    "INVALIDATED",
]
EvaluationStatus = Literal[
    "PENDING_ENTRY",
    "ENTRY_TRIGGERED",
    "TARGET_HIT",
    "STOP_LOSS_HIT",
    "AMBIGUOUS",
    "NO_ENTRY_EXPIRED",
    "INVALID_DATA",
    "CANCELLED",
]
EntryCondition = Literal[
    "CROSS_ABOVE",
    "CROSS_BELOW",
    "AT_OR_ABOVE",
    "AT_OR_BELOW",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StockCreate(StrictModel):
    trading_symbol: str = Field(min_length=1, max_length=40)
    company_name: str = Field(min_length=1, max_length=200)
    exchange: Exchange
    instrument_token: str | None = Field(default=None, max_length=100)
    sector: str = Field(min_length=1, max_length=100)
    enabled: bool = True
    monitoring_frequency: str = Field(default="scheduled", max_length=100)
    tags: list[str] = Field(default_factory=list)
    notes: str = Field(default="", max_length=4000)
    idempotency_key: str | None = Field(default=None, max_length=200)

    @field_validator("trading_symbol")
    @classmethod
    def normalize_symbol(cls, value: str) -> str:
        return value.strip().upper()


class StockUpdate(StrictModel):
    stock_id: UUID
    company_name: str | None = Field(default=None, min_length=1, max_length=200)
    instrument_token: str | None = Field(default=None, max_length=100)
    sector: str | None = Field(default=None, min_length=1, max_length=100)
    monitoring_frequency: str | None = Field(default=None, max_length=100)
    tags: list[str] | None = None
    notes: str | None = Field(default=None, max_length=4000)


class StockReference(StrictModel):
    stock_id: UUID


class StockList(StrictModel):
    enabled_only: bool = False
    limit: int = Field(default=100, ge=1, le=500)
    cursor: str | None = None


class StockSearch(StrictModel):
    query: str = Field(min_length=1, max_length=200)
    exchange: Exchange | None = None
    enabled_only: bool = False
    limit: int = Field(default=100, ge=1, le=500)


class PredictionCreate(StrictModel):
    stock_id: UUID
    analysis_date: date
    analysis_timestamp: datetime
    analysis_session: Session
    reference_price: float = Field(gt=0)
    decision: Decision
    suggested_entry_price: float | None = Field(default=None, gt=0)
    entry_condition: EntryCondition | None = None
    entry_price: float | None = Field(default=None, gt=0)
    target_price: float | None = Field(default=None, gt=0)
    stop_loss: float | None = Field(default=None, gt=0)
    expected_direction: Direction
    confidence_score: float = Field(ge=0, le=100)
    reasoning: str = Field(min_length=1, max_length=10000)
    technical_indicators: dict[str, Any] = Field(default_factory=dict)
    market_conditions: dict[str, Any] = Field(default_factory=dict)
    news_context: dict[str, Any] = Field(default_factory=dict)
    risk_factors: list[str] = Field(default_factory=list)
    invalidation_conditions: list[str] = Field(default_factory=list)
    prediction_horizon: Horizon
    expected_return_percentage: float | None = None
    original_ist_timestamp: str | None = Field(default=None, max_length=100)
    amends_prediction_id: UUID | None = None
    amendment_reason: str | None = Field(default=None, max_length=4000)
    idempotency_key: str | None = Field(default=None, max_length=200)

    @field_validator("analysis_timestamp")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("analysis_timestamp must include a UTC offset")
        return value

    @model_validator(mode="after")
    def validate_amendment(self) -> "PredictionCreate":
        if self.amends_prediction_id and not self.amendment_reason:
            raise ValueError("amendment_reason is required when amends_prediction_id is set")
        return self


class PredictionReference(StrictModel):
    prediction_id: UUID


class PredictionDateInput(StrictModel):
    analysis_date: date
    limit: int = Field(default=100, ge=1, le=500)
    cursor: str | None = None


class PredictionStatusInput(StrictModel):
    status: PredictionStatus
    limit: int = Field(default=100, ge=1, le=500)
    cursor: str | None = None


class ReassessmentCreate(StrictModel):
    original_prediction_id: UUID
    reassessment_timestamp: datetime
    current_market_price: float = Field(gt=0)
    volume_change: float | None = None
    updated_decision: Decision
    prediction_status: ReassessmentStatus
    revised_entry: float | None = Field(default=None, gt=0)
    revised_target: float | None = Field(default=None, gt=0)
    revised_stop_loss: float | None = Field(default=None, gt=0)
    reasoning: str = Field(min_length=1, max_length=10000)
    risk_changes: list[str] = Field(default_factory=list)
    idempotency_key: str | None = Field(default=None, max_length=200)

    @field_validator("reassessment_timestamp")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reassessment_timestamp must include a UTC offset")
        return value


class ReassessmentListInput(StrictModel):
    original_prediction_id: UUID
    limit: int = Field(default=100, ge=1, le=500)
    cursor: str | None = None


class OHLC(StrictModel):
    timestamp: datetime
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: float = Field(ge=0)

    @field_validator("timestamp")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a UTC offset")
        return value

    @model_validator(mode="after")
    def validate_prices(self) -> "OHLC":
        if self.high < self.low:
            raise ValueError("high cannot be lower than low")
        if not self.low <= self.open <= self.high or not self.low <= self.close <= self.high:
            raise ValueError("open and close must fall within low and high")
        return self


class EvaluationInput(StrictModel):
    prediction_id: UUID
    actual_price: float = Field(gt=0)
    actual_timestamp: datetime
    actual_ohlc: OHLC | None = None
    market_bars: list[OHLC] = Field(default_factory=list)
    brokerage_percentage: float = Field(default=0, ge=0)
    taxes_percentage: float = Field(default=0, ge=0)
    slippage_percentage: float = Field(default=0, ge=0)
    market_calendar_status: Literal[
        "TRADING_DAY", "HOLIDAY", "MISSING", "UNKNOWN"
    ] = "UNKNOWN"
    corporate_action_context: str | None = Field(default=None, max_length=4000)
    data_quality_notes: list[str] = Field(default_factory=list)
    data_source: str = Field(default="SUPPLIED_MARKET_DATA", min_length=1, max_length=200)
    data_quality: Literal[
        "FULL_INTRADAY", "DAILY_OHLC", "SNAPSHOT_ONLY", "MISSING"
    ] = "FULL_INTRADAY"
    requires_intrabar_data: bool = False
    allow_correction: bool = False
    idempotency_key: str | None = Field(default=None, max_length=200)

    @field_validator("actual_timestamp")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("actual_timestamp must include a UTC offset")
        return value


class EvaluateStockInput(StrictModel):
    stock_id: UUID
    evaluations: list[EvaluationInput] = Field(min_length=1, max_length=500)


class PerformanceInput(StrictModel):
    stock_id: UUID | None = None
    horizon: Horizon | None = None
    limit: int = Field(default=100, ge=1, le=500)
    cursor: str | None = None


class EvaluationHistoryInput(StrictModel):
    prediction_id: UUID


class EvaluationFilterInput(StrictModel):
    stock: str | None = Field(default=None, max_length=100)
    date_from: datetime | None = None
    date_to: datetime | None = None
    outcome: EvaluationOutcome | None = None
    prediction_horizon: Horizon | None = None
    decision: Decision | None = None
    limit: int = Field(default=100, ge=1, le=500)
    cursor: str | None = None


class SnapshotCreate(StrictModel):
    stock_id: UUID
    timestamp: datetime
    price: float = Field(gt=0)
    open: float | None = Field(default=None, gt=0)
    high: float | None = Field(default=None, gt=0)
    low: float | None = Field(default=None, gt=0)
    close: float | None = Field(default=None, gt=0)
    volume: float | None = Field(default=None, ge=0)
    indicators: dict[str, Any] = Field(default_factory=dict)
    source: str = Field(min_length=1, max_length=200)
    original_ist_timestamp: str | None = Field(default=None, max_length=100)
    idempotency_key: str | None = Field(default=None, max_length=200)

    @field_validator("timestamp")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a UTC offset")
        return value


class SnapshotListInput(StrictModel):
    stock_id: UUID
    limit: int = Field(default=100, ge=1, le=500)
    cursor: str | None = None


class DailyReportInput(StrictModel):
    analysis_date: date


class StockComparisonInput(StrictModel):
    stock_ids: list[UUID] = Field(min_length=1, max_length=100)


class PredictionHistoryInput(StrictModel):
    stock_id: UUID | None = None
    limit: int = Field(default=100, ge=1, le=500)
    cursor: str | None = None


class PreviousPredictionInput(StrictModel):
    stock_id: UUID
    before_timestamp: datetime
    limit: int = Field(default=100, ge=1, le=500)
    cursor: str | None = None
