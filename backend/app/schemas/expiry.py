"""Pydantic schemas for Expiry Intelligence (Core Feature 2)."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ExpiryStatus = Literal["EXPIRED", "EXPIRING_30D", "AT_RISK", "SAFE"]
ExpiryAction = Literal[
    "FLAG_FOR_DISPOSAL",
    "TRANSFER_TO_HIGHER_DEMAND_FACILITY",
    "DISCOUNT_OR_RETURN_TO_SUPPLIER",
    "PRIORITIZE_DISPATCH_FIRST",
    "NONE",
]


class ExpiryRiskItem(BaseModel):
    """FEFO batch-level expiry risk and wastage assessment.

    Maps to Core Feature 2: Expiry Intelligence.

    Attributes:
        batch_id: InventoryBatch primary key.
        batch_number: Manufacturer/simulated batch identifier.
        facility_id: Facility primary key.
        facility_code: Facility code (e.g., FAC-B).
        facility_name: Facility display name.
        medicine_id: Medicine primary key.
        medicine_sku: Medicine SKU (e.g., MED-X).
        medicine_name: Medicine display name.
        unit_cost: Medicine unit cost in USD.
        quantity_on_hand: Current batch units on hand.
        expiry_date: Batch expiration date.
        days_to_expiry: Signed days until expiry (negative if already expired).
        fefo_rank: 1-based FEFO dispatch rank among non-expired batches (0 if expired).
        forecast_daily_demand: Forecasted daily consumption at this facility.
        projected_consumed_before_expiry: Units expected to be consumed under FEFO.
        expected_wastage_units: Units projected to expire unused.
        expected_wastage_value: Financial value of expected wastage (USD).
        expiry_status: Classification (EXPIRED, EXPIRING_30D, AT_RISK, SAFE).
        recommended_action: Action code for operators.
        action_summary: Human-readable recommendation explanation.
    """

    model_config = ConfigDict(extra="forbid")

    batch_id: int
    batch_number: str
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    unit_cost: float = Field(ge=0.0)
    quantity_on_hand: int = Field(ge=0)
    expiry_date: date
    days_to_expiry: int
    fefo_rank: int = Field(ge=0)
    forecast_daily_demand: float = Field(ge=0.0)
    projected_consumed_before_expiry: int = Field(ge=0)
    expected_wastage_units: int = Field(ge=0)
    expected_wastage_value: float = Field(ge=0.0)
    expiry_status: ExpiryStatus
    recommended_action: ExpiryAction
    action_summary: str


class PaginatedExpiryRiskResponse(BaseModel):
    """Paginated response wrapper for GET /api/v1/expiry-risks.

    Attributes:
        items: Current page of ExpiryRiskItem records.
        total: Total matching batches before pagination.
        page: 1-based page number.
        page_size: Maximum items per page.
        total_pages: Total available pages.
        total_expected_wastage_units: Aggregate wasted units across filtered matches.
        total_expected_wastage_value: Aggregate wasted USD value across filtered matches.
        as_of_date: Anchor date used for expiry calculations.
        simulated_data_only: Confirms simulated-only safety invariant.
    """

    model_config = ConfigDict(extra="forbid")

    items: list[ExpiryRiskItem]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)
    total_expected_wastage_units: int = Field(ge=0)
    total_expected_wastage_value: float = Field(ge=0.0)
    as_of_date: date
    simulated_data_only: Literal[True]
