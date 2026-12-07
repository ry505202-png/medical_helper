"""Vectorized Procurement Planning service for MediSync (Core Feature 4).

Computes reorder points (demand during lead time + demand-variability safety stock
at configurable service level, defaulting to 95%) and optimal reorder quantities
strictly for residual shortages remaining after accounting for proposed/approved
redistribution transfers and open orders.
"""

from __future__ import annotations

from datetime import date
from statistics import NormalDist
from typing import Final

import numpy as np
import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.facility import Facility
from app.models.medicine import Medicine
from app.models.procurement import ProcurementRecommendation
from app.models.transfer import TransferProposal
from app.schemas.procurement import (
    ProcurementReasonCode,
    ProcurementRecommendationItem,
    ProcurementUrgency,
)
from app.services.forecast import Z_90, get_stockout_risks
from app.services.redistribution import list_persisted_proposals

DEFAULT_SERVICE_LEVEL: Final[float] = 0.95
DEFAULT_REVIEW_PERIOD_DAYS: Final[int] = 14

_URGENCY_ORDER: Final[dict[ProcurementUrgency, int]] = {
    "CRITICAL": 0,
    "HIGH": 1,
    "MEDIUM": 2,
    "LOW": 3,
}


def service_level_z_score(service_level: float) -> float:
    """Return standard normal z-score for a target cycle service level.

    Args:
        service_level: Target probability of no stockout during lead time (0.80..0.999).

    Returns:
        Corresponding standard normal quantile z-score.

    Raises:
        ValueError: If service_level is outside [0.80, 0.999].
    """
    if not (0.80 <= service_level <= 0.999):
        raise ValueError("service_level must be between 0.80 and 0.999.")
    return float(NormalDist().inv_cdf(service_level))


def _classify_procurement_urgency(
    net_available: int,
    net_days_of_supply: float,
    effective_lead_time_days: int,
) -> ProcurementUrgency:
    """Classify procurement urgency from post-redistribution runway vs lead time."""
    if net_available == 0 or net_days_of_supply < float(effective_lead_time_days):
        return "CRITICAL"
    if net_days_of_supply < float(effective_lead_time_days) + 7.0:
        return "HIGH"
    if net_days_of_supply < float(effective_lead_time_days) + 14.0:
        return "MEDIUM"
    return "LOW"


def _classify_reason_code(
    redistributed_inbound: int,
    net_available: int,
    net_days_of_supply: float,
    effective_lead_time_days: int,
) -> ProcurementReasonCode:
    """Assign structured reason code explaining why procurement is triggered."""
    if redistributed_inbound > 0:
        return "RESIDUAL_SHORTAGE_AFTER_REDISTRIBUTION"
    if net_available == 0 or net_days_of_supply < float(effective_lead_time_days):
        return "LEAD_TIME_BREACH_IMMEDIATE_ORDER"
    return "BELOW_REORDER_POINT"


def compute_procurement_frame(
    state_df: pd.DataFrame,
    as_of_date: date,
    service_level: float = DEFAULT_SERVICE_LEVEL,
    review_period_days: int = DEFAULT_REVIEW_PERIOD_DAYS,
) -> pd.DataFrame:
    """Compute vectorized reorder points and residual-shortage procurement plans.

    Args:
        state_df: DataFrame with facility/medicine metadata, usable_stock,
            forecast_daily_demand, demand_std, effective_lead_time_days,
            redistributed_inbound_units, redistributed_outbound_units, and
            open_ordered_units.
        as_of_date: Anchor date for suggested order placement.
        service_level: Cycle service level in [0.80, 0.999] (default 0.95).
        review_period_days: Replenishment cycle cover horizon in days (default 14).

    Returns:
        DataFrame containing only pairs with shortage remaining after redistribution.
    """
    z_val = service_level_z_score(service_level)
    if state_df.empty:
        return pd.DataFrame()

    df = state_df.copy()
    demand = np.maximum(0.0, df["forecast_daily_demand"].to_numpy(dtype=np.float64))
    sigma = np.maximum(0.0, df["demand_std"].to_numpy(dtype=np.float64))
    lead = np.maximum(0, df["effective_lead_time_days"].to_numpy(dtype=np.int64))
    usable = np.maximum(0, df["usable_stock"].to_numpy(dtype=np.int64))
    inbound = np.maximum(0, df["redistributed_inbound_units"].to_numpy(dtype=np.int64))
    outbound = np.maximum(0, df["redistributed_outbound_units"].to_numpy(dtype=np.int64))
    ordered = np.maximum(0, df["open_ordered_units"].to_numpy(dtype=np.int64))
    unit_cost = np.maximum(0.0, df["unit_cost"].to_numpy(dtype=np.float64))

    lead_time_demand = demand * lead.astype(np.float64)
    safety_stock = np.where(
        (demand > 0.0) & (lead > 0),
        np.ceil(z_val * sigma * np.sqrt(lead.astype(np.float64))).astype(np.int64),
        0,
    )
    reorder_point = np.where(
        demand > 0.0,
        np.ceil(lead_time_demand).astype(np.int64) + safety_stock,
        0,
    )
    net_available = np.maximum(0, usable + inbound - outbound + ordered)
    target_stock = np.where(
        demand > 0.0,
        reorder_point + np.ceil(demand * float(review_period_days)).astype(np.int64),
        0,
    )
    shortage_remaining = np.maximum(0, target_stock - net_available)

    needs_order = (demand > 0.0) & (net_available <= reorder_point) & (shortage_remaining > 0)
    if not np.any(needs_order):
        return pd.DataFrame()

    filtered = df.loc[needs_order].copy()
    idx = np.flatnonzero(needs_order)

    filtered["effective_lead_time_days"] = lead[idx]
    filtered["service_level"] = service_level
    filtered["forecast_daily_demand"] = np.round(demand[idx], 4)
    filtered["lead_time_demand"] = np.round(lead_time_demand[idx], 2)
    filtered["safety_stock_units"] = safety_stock[idx]
    filtered["reorder_point"] = reorder_point[idx]
    filtered["usable_stock"] = usable[idx]
    filtered["redistributed_inbound_units"] = inbound[idx]
    filtered["redistributed_outbound_units"] = outbound[idx]
    filtered["open_ordered_units"] = ordered[idx]
    filtered["net_available_stock"] = net_available[idx]
    filtered["shortage_remaining"] = shortage_remaining[idx]
    filtered["recommended_order_quantity"] = shortage_remaining[idx]
    filtered["estimated_cost"] = np.round(
        shortage_remaining[idx].astype(np.float64) * unit_cost[idx],
        2,
    )
    filtered["suggested_order_date"] = as_of_date

    net_days_arr = net_available[idx].astype(np.float64) / demand[idx]
    urgencies: list[ProcurementUrgency] = [
        _classify_procurement_urgency(int(net_u), float(net_d), int(lt))
        for net_u, net_d, lt in zip(
            net_available[idx].tolist(),
            net_days_arr.tolist(),
            lead[idx].tolist(),
            strict=True,
        )
    ]
    reasons: list[ProcurementReasonCode] = [
        _classify_reason_code(int(inb), int(net_u), float(net_d), int(lt))
        for inb, net_u, net_d, lt in zip(
            inbound[idx].tolist(),
            net_available[idx].tolist(),
            net_days_arr.tolist(),
            lead[idx].tolist(),
            strict=True,
        )
    ]

    rationales = [
        (
            f"Order {int(qty)} {unit}(s) of {sku} for {f_code}: net stock {int(net_u)} "
            f"(usable {int(u_stk)} + inbound transfer {int(inb)} - outbound {int(outb)} + "
            f"open orders {int(ord_u)}) is at/below ROP {int(rop)} "
            f"(lead-time demand {ltd:.1f} + {int(ss)} safety stock at {service_level:.0%} SL). "
            f"Estimated cost ${float(cost):,.2f}."
        )
        for qty, unit, sku, f_code, net_u, u_stk, inb, outb, ord_u, rop, ltd, ss, cost in zip(
            filtered["recommended_order_quantity"].tolist(),
            filtered["unit"].tolist(),
            filtered["medicine_sku"].tolist(),
            filtered["facility_code"].tolist(),
            filtered["net_available_stock"].tolist(),
            filtered["usable_stock"].tolist(),
            filtered["redistributed_inbound_units"].tolist(),
            filtered["redistributed_outbound_units"].tolist(),
            filtered["open_ordered_units"].tolist(),
            filtered["reorder_point"].tolist(),
            filtered["lead_time_demand"].tolist(),
            filtered["safety_stock_units"].tolist(),
            filtered["estimated_cost"].tolist(),
            strict=True,
        )
    ]

    filtered["urgency"] = urgencies
    filtered["reason_code"] = reasons
    filtered["rationale"] = rationales
    filtered["urgency_order"] = [_URGENCY_ORDER[u] for u in urgencies]

    sorted_df: pd.DataFrame = filtered.sort_values(
        by=["urgency_order", "estimated_cost", "facility_code", "medicine_sku"],
        ascending=[True, False, True, True],
    )
    return sorted_df


def get_procurement_recommendations(
    session: Session,
    as_of_date: date | None = None,
    service_level: float = DEFAULT_SERVICE_LEVEL,
    review_period_days: int = DEFAULT_REVIEW_PERIOD_DAYS,
    persist_drafts: bool = True,
) -> list[ProcurementRecommendationItem]:
    """Compute residual procurement recommendations after redistribution proposals.

    Args:
        session: Active SQLAlchemy Session.
        as_of_date: Optional anchor date (defaults to date.today()).
        service_level: Target service level in [0.80, 0.999] (default 0.95).
        review_period_days: Order cover horizon beyond ROP (default 14 days).
        persist_drafts: Whether to refresh DRAFT rows in procurement_recommendations.

    Returns:
        Ordered list of ProcurementRecommendationItem records.
    """
    service_level_z_score(service_level)
    anchor_date = as_of_date or date.today()

    stockout_items = get_stockout_risks(session, as_of_date=anchor_date)
    if not stockout_items:
        return []

    # Ensure redistribution proposals are materialized so we never double-count.
    list_persisted_proposals(session, generate_if_empty=True, as_of_date=anchor_date)

    fac_meta = {
        fid: int(lt)
        for fid, lt in session.execute(select(Facility.id, Facility.lead_time_days)).all()
    }
    med_meta = {
        mid: (str(unit), float(cost), int(lt))
        for mid, unit, cost, lt in session.execute(
            select(Medicine.id, Medicine.unit, Medicine.unit_cost, Medicine.lead_time_days)
        ).all()
    }

    # Count only active (PENDING or APPROVED) redistribution proposals; ignore REJECTED.
    inbound_rows = session.execute(
        select(
            TransferProposal.target_facility_id,
            TransferProposal.medicine_id,
            func.coalesce(func.sum(TransferProposal.proposed_quantity), 0),
        )
        .where(TransferProposal.status.in_(("PENDING", "APPROVED")))
        .group_by(TransferProposal.target_facility_id, TransferProposal.medicine_id)
    ).all()
    inbound_map: dict[tuple[int, int], int] = {
        (int(fid), int(mid)): int(qty) for fid, mid, qty in inbound_rows
    }

    outbound_rows = session.execute(
        select(
            TransferProposal.source_facility_id,
            TransferProposal.medicine_id,
            func.coalesce(func.sum(TransferProposal.proposed_quantity), 0),
        )
        .where(TransferProposal.status.in_(("PENDING", "APPROVED")))
        .group_by(TransferProposal.source_facility_id, TransferProposal.medicine_id)
    ).all()
    outbound_map: dict[tuple[int, int], int] = {
        (int(fid), int(mid)): int(qty) for fid, mid, qty in outbound_rows
    }

    ordered_rows = session.execute(
        select(
            ProcurementRecommendation.facility_id,
            ProcurementRecommendation.medicine_id,
            func.coalesce(func.sum(ProcurementRecommendation.recommended_quantity), 0),
        )
        .where(ProcurementRecommendation.status == "ORDERED")
        .group_by(ProcurementRecommendation.facility_id, ProcurementRecommendation.medicine_id)
    ).all()
    ordered_map: dict[tuple[int, int], int] = {
        (int(fid), int(mid)): int(qty) for fid, mid, qty in ordered_rows
    }

    records = []
    for s_item in stockout_items:
        unit, cost, med_lt = med_meta[s_item.medicine_id]
        eff_lt = fac_meta[s_item.facility_id] + med_lt
        demand_std = (
            max(0.0, (s_item.demand_p90 - s_item.forecast_daily_demand) / Z_90)
            if s_item.forecast_daily_demand > 0.0
            else 0.0
        )
        key = (s_item.facility_id, s_item.medicine_id)
        records.append(
            {
                "facility_id": s_item.facility_id,
                "facility_code": s_item.facility_code,
                "facility_name": s_item.facility_name,
                "medicine_id": s_item.medicine_id,
                "medicine_sku": s_item.medicine_sku,
                "medicine_name": s_item.medicine_name,
                "unit": unit,
                "unit_cost": cost,
                "effective_lead_time_days": eff_lt,
                "forecast_daily_demand": s_item.forecast_daily_demand,
                "demand_std": demand_std,
                "usable_stock": s_item.usable_stock,
                "redistributed_inbound_units": inbound_map.get(key, 0),
                "redistributed_outbound_units": outbound_map.get(key, 0),
                "open_ordered_units": ordered_map.get(key, 0),
            }
        )

    plan_df = compute_procurement_frame(
        pd.DataFrame(records),
        as_of_date=anchor_date,
        service_level=service_level,
        review_period_days=review_period_days,
    )

    if persist_drafts:
        session.execute(
            delete(ProcurementRecommendation).where(ProcurementRecommendation.status == "DRAFT")
        )
        if not plan_df.empty:
            for (
                f_id,
                m_id,
                qty,
                order_dt,
                est_cost,
                rop,
                ss,
                inb,
                urg,
                rc,
                rat,
            ) in zip(
                plan_df["facility_id"].tolist(),
                plan_df["medicine_id"].tolist(),
                plan_df["recommended_order_quantity"].tolist(),
                plan_df["suggested_order_date"].tolist(),
                plan_df["estimated_cost"].tolist(),
                plan_df["reorder_point"].tolist(),
                plan_df["safety_stock_units"].tolist(),
                plan_df["redistributed_inbound_units"].tolist(),
                plan_df["urgency"].tolist(),
                plan_df["reason_code"].tolist(),
                plan_df["rationale"].tolist(),
                strict=True,
            ):
                session.add(
                    ProcurementRecommendation(
                        facility_id=int(f_id),
                        medicine_id=int(m_id),
                        recommended_quantity=int(qty),
                        recommended_order_date=order_dt,
                        estimated_cost=float(est_cost),
                        reorder_point=int(rop),
                        safety_stock_units=int(ss),
                        redistributed_inbound_units=int(inb),
                        urgency=str(urg),
                        reason_code=str(rc),
                        status="DRAFT",
                        rationale=str(rat),
                    )
                )
        session.commit()

    if plan_df.empty:
        return []

    return [
        ProcurementRecommendationItem(
            facility_id=int(f_id),
            facility_code=str(f_code),
            facility_name=str(f_name),
            medicine_id=int(m_id),
            medicine_sku=str(m_sku),
            medicine_name=str(m_name),
            unit=str(unit_name),
            unit_cost=round(float(cost_val), 4),
            effective_lead_time_days=int(eff_lt_val),
            service_level=float(sl_val),
            forecast_daily_demand=float(f_dem),
            lead_time_demand=float(ltd_val),
            safety_stock_units=int(ss_val),
            reorder_point=int(rop_val),
            usable_stock=int(u_stk),
            redistributed_inbound_units=int(inb_val),
            redistributed_outbound_units=int(outb_val),
            open_ordered_units=int(ord_val),
            net_available_stock=int(net_val),
            shortage_remaining=int(short_val),
            recommended_order_quantity=int(qty_val),
            estimated_cost=round(float(est_cost_val), 2),
            suggested_order_date=order_dt_val,
            urgency=urg_val,
            reason_code=rc_val,
            rationale=str(rat_val),
        )
        for (
            f_id,
            f_code,
            f_name,
            m_id,
            m_sku,
            m_name,
            unit_name,
            cost_val,
            eff_lt_val,
            sl_val,
            f_dem,
            ltd_val,
            ss_val,
            rop_val,
            u_stk,
            inb_val,
            outb_val,
            ord_val,
            net_val,
            short_val,
            qty_val,
            est_cost_val,
            order_dt_val,
            urg_val,
            rc_val,
            rat_val,
        ) in zip(
            plan_df["facility_id"].tolist(),
            plan_df["facility_code"].tolist(),
            plan_df["facility_name"].tolist(),
            plan_df["medicine_id"].tolist(),
            plan_df["medicine_sku"].tolist(),
            plan_df["medicine_name"].tolist(),
            plan_df["unit"].tolist(),
            plan_df["unit_cost"].tolist(),
            plan_df["effective_lead_time_days"].tolist(),
            plan_df["service_level"].tolist(),
            plan_df["forecast_daily_demand"].tolist(),
            plan_df["lead_time_demand"].tolist(),
            plan_df["safety_stock_units"].tolist(),
            plan_df["reorder_point"].tolist(),
            plan_df["usable_stock"].tolist(),
            plan_df["redistributed_inbound_units"].tolist(),
            plan_df["redistributed_outbound_units"].tolist(),
            plan_df["open_ordered_units"].tolist(),
            plan_df["net_available_stock"].tolist(),
            plan_df["shortage_remaining"].tolist(),
            plan_df["recommended_order_quantity"].tolist(),
            plan_df["estimated_cost"].tolist(),
            plan_df["suggested_order_date"].tolist(),
            plan_df["urgency"].tolist(),
            plan_df["reason_code"].tolist(),
            plan_df["rationale"].tolist(),
            strict=True,
        )
    ]


def filter_procurement_recommendations(
    items: list[ProcurementRecommendationItem],
    facility: str | None = None,
    medicine: str | None = None,
    urgency: ProcurementUrgency | None = None,
    reason_code: ProcurementReasonCode | None = None,
) -> list[ProcurementRecommendationItem]:
    """Filter procurement recommendations by facility, medicine, urgency, and reason code."""
    filtered = items
    if facility is not None:
        norm = facility.strip().upper()
        filtered = [
            item
            for item in filtered
            if item.facility_code.upper() == norm or str(item.facility_id) == facility.strip()
        ]
    if medicine is not None:
        norm = medicine.strip().upper()
        filtered = [
            item
            for item in filtered
            if item.medicine_sku.upper() == norm or str(item.medicine_id) == medicine.strip()
        ]
    if urgency is not None:
        filtered = [item for item in filtered if item.urgency == urgency]
    if reason_code is not None:
        filtered = [item for item in filtered if item.reason_code == reason_code]
    return filtered
