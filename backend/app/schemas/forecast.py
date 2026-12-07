"""Pydantic schemas for Predictive Stockout forecasting and risk scoring."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RiskLevel = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
ForecastMethod = Literal["holt_winters", "moving_average"]


class StockoutRiskItem(BaseModel):
    """Stockout forecast and risk assessment for one facility-medicine pair.

    Maps to Core Feature 1: Predictive Stockout.

    Attributes:
        facility_id: Facility primary key.
        facility_code: Facility code (e.g., FAC-A).
        facility_name: Facility display name.
        medicine_id: Medicine primary key.
        medicine_sku: Medicine SKU (e.g., MED-X).
        medicine_name: Medicine display name.
        usable_stock: Total non-expired units on hand as of anchor date.
        expired_stock: Total already-expired units excluded from usable stock.
        forecast_daily_demand: Point forecast of daily demand (units/day).
        demand_p10: Lower 10th-percentile daily demand estimate.
        demand_p90: Upper 90th-percentile daily demand estimate.
        days_until_stockout: Projected days until usable stock hits 0, or None if 0 demand.
        days_until_stockout_p10: Pessimistic (P10) days until stockout at P90 demand.
        days_until_stockout_p90: Optimistic (P90) days until stockout at P10 demand.
        stockout_date: Projected calendar date of stockout, or None if 0 demand.
        risk_level: Risk tier (CRITICAL < 7d, HIGH < 14d, MEDIUM < 30d, LOW >= 30d).
        forecast_method: Algorithm used ('holt_winters' or 'moving_average').
        history_days: Count of observed consumption days available for this pair.
    """

    model_config = ConfigDict(extra="forbid")

    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    medicine_sku: str
    medicine_name: str
    usable_stock: int = Field(ge=0)
    expired_stock: int = Field(ge=0)
    forecast_daily_demand: float = Field(ge=0.0)
    demand_p10: float = Field(ge=0.0)
    demand_p90: float = Field(ge=0.0)
    days_until_stockout: float | None = Field(default=None, ge=0.0)
    days_until_stockout_p10: float | None = Field(default=None, ge=0.0)
    days_until_stockout_p90: float | None = Field(default=None, ge=0.0)
    stockout_date: date | None = None
    risk_level: RiskLevel
    forecast_method: ForecastMethod
    history_days: int = Field(ge=0)


class PaginatedStockoutRiskResponse(BaseModel):
    """Paginated response wrapper for GET /api/v1/stockout-risks.

    Attributes:
        items: Current page of StockoutRiskItem records.
        total: Total matching records before pagination.
        page: 1-based page number.
        page_size: Maximum items per page.
        total_pages: Total number of available pages.
        as_of_date: Anchor date used for stockout and expiry calculations.
        simulated_data_only: Confirms simulated-only safety invariant.
    """

    model_config = ConfigDict(extra="forbid")

    items: list[StockoutRiskItem]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total_pages: int = Field(ge=0)
    as_of_date: date
    simulated_data_only: Literal[True]
