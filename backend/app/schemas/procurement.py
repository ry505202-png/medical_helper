"""Pydantic schemas for Procurement Planning (Core Feature 4)."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ProcurementUrgency = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
ProcurementReasonCode = Literal[
    "RESIDUAL_SHORTAGE_AFTER_REDISTRIBUTION",
    "LEAD_TIME_BREACH_IMMEDIATE_ORDER",
    "BELOW_REORDER_POINT",
]
ProcurementStatus = Literal["DRAFT", "ACKNOWLEDGED", "ORDERED", "DISMISSED"]


class ProcurementRecommendationItem(BaseModel):
    """Single facility-medicine procurement plan after redistribution accounting.

    Maps to Core Feature 4: Procurement Planning.
    """

    model_config = ConfigDict(extra="forbid")

    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    unit: str
    unit_cost: float = Field(ge=0.0)
    effective_lead_time_days: int = Field(ge=0)
    service_level: float = Field(ge=0.8, le=0.999)
    forecast_daily_demand: float = Field(ge=0.0)
    lead_time_demand: float = Field(ge=0.0)
    safety_stock_units: int = Field(ge=0)
    reorder_point: int = Field(ge=0)
    usable_stock: int = Field(ge=0)
    redistributed_inbound_units: int = Field(ge=0)
    redistributed_outbound_units: int = Field(ge=0)
    open_ordered_units: int = Field(ge=0)
    net_available_stock: int = Field(ge=0)
    shortage_remaining: int = Field(gt=0)
    recommended_order_quantity: int = Field(gt=0)
    estimated_cost: float = Field(ge=0.0)
    suggested_order_date: date
    urgency: ProcurementUrgency
    reason_code: ProcurementReasonCode
    rationale: str


class PaginatedProcurementResponse(BaseModel):
    """Paginated response wrapper for GET /api/v1/procurement-recommendations."""

    model_config = ConfigDict(extra="forbid")

    items: list[ProcurementRecommendationItem]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)
    total_recommended_units: int = Field(ge=0)
    total_estimated_cost: float = Field(ge=0.0)
    service_level: float = Field(ge=0.8, le=0.999)
    as_of_date: date
    simulated_data_only: Literal[True]
