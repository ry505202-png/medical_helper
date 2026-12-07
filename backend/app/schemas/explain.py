"""Pydantic schemas for AI Decision Intelligence explanations and assistant (Core Feature 5)."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ExplanationSource = Literal["gemini", "deterministic_fallback"]
AssistantSource = Literal["gemini", "deterministic_fallback", "guardrail"]
TrendDirection = Literal["INCREASING", "DECREASING", "STABLE", "NO_HISTORY"]


class GroundedPeerFacilitySummary(BaseModel):
    """Grounded peer facility status for the same medicine."""

    model_config = ConfigDict(extra="forbid")

    facility_code: str
    facility_name: str
    usable_stock: int = Field(ge=0)
    forecast_daily_demand: float = Field(ge=0.0)
    days_until_stockout: float | None = Field(default=None, ge=0.0)
    risk_level: str


class GroundedTransferSummary(BaseModel):
    """Grounded redistribution proposal context entry."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: int
    source_facility_code: str
    target_facility_code: str
    batch_number: str
    quantity: int = Field(gt=0)
    transit_hours: float = Field(ge=0.0)
    risk_reduced: float = Field(ge=0.0)
    wastage_avoided: int = Field(ge=0)
    status: str


class GroundedProcurementSummary(BaseModel):
    """Grounded procurement recommendation context entry."""

    model_config = ConfigDict(extra="forbid")

    recommended_order_quantity: int = Field(gt=0)
    estimated_cost: float = Field(ge=0.0)
    reorder_point: int = Field(ge=0)
    safety_stock_units: int = Field(ge=0)
    urgency: str
    reason_code: str


class GroundedRiskContext(BaseModel):
    """Structured, purely model-derived context supplied to Gemini or fallback templates."""

    model_config = ConfigDict(extra="forbid")

    risk_id: str
    as_of_date: date
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    usable_stock: int = Field(ge=0)
    expired_stock: int = Field(ge=0)
    expiring_at_risk_units: int = Field(ge=0)
    forecast_daily_demand: float = Field(ge=0.0)
    recent_7d_avg_demand: float = Field(ge=0.0)
    prior_21d_avg_demand: float = Field(ge=0.0)
    trend_pct: float
    trend_direction: TrendDirection
    days_until_stockout: float | None = Field(default=None, ge=0.0)
    stockout_date: date | None = None
    risk_level: str
    effective_lead_time_days: int = Field(ge=0)
    affected_facilities: list[GroundedPeerFacilitySummary]
    proposed_transfers: list[GroundedTransferSummary]
    procurement_plan: GroundedProcurementSummary | None = None


class LLMExplanationPayload(BaseModel):
    """Strict output schema enforced on Gemini JSON explanation responses."""

    model_config = ConfigDict(extra="forbid")

    why_shortage: str = Field(min_length=10, max_length=1200)
    affected_facilities: str = Field(min_length=5, max_length=1000)
    recommended_action: str = Field(min_length=10, max_length=1200)
    summary: str = Field(min_length=10, max_length=800)


class RiskExplanationResponse(BaseModel):
    """Response returned by GET /api/v1/explanations/{risk_id}."""

    model_config = ConfigDict(extra="forbid")

    risk_id: str
    source: ExplanationSource
    cache_hit: bool
    input_hash: str
    validation_passed: bool
    fallback_reason: str | None = None
    why_shortage: str
    affected_facilities: str
    recommended_action: str
    summary: str
    context: GroundedRiskContext
    simulated_data_only: Literal[True]


class AssistantQueryRequest(BaseModel):
    """Strict input payload for POST /api/v1/assistant."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3, max_length=500)
    as_of_date: date | None = None


class LLMAssistantPayload(BaseModel):
    """Strict output schema enforced on Gemini assistant JSON responses."""

    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=5, max_length=1500)
    cited_entities: list[str] = Field(default_factory=list, max_length=30)


class AssistantResponse(BaseModel):
    """Response returned by POST /api/v1/assistant."""

    model_config = ConfigDict(extra="forbid")

    question: str
    answer: str
    refused: bool
    safety_flags: list[str] = Field(default_factory=list)
    source: AssistantSource
    cache_hit: bool
    cited_entities: list[str] = Field(default_factory=list)
    as_of_date: date
    simulated_data_only: Literal[True]
