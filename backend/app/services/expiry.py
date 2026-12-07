"""Vectorized FEFO expiry risk and wastage intelligence for MediSync.

Implements Core Feature 2 (Expiry Intelligence) using First-Expiry-First-Out
(FEFO) consumption projection against forecasted demand to identify expired,
near-expiry, and wastage-at-risk inventory batches.
"""

from __future__ import annotations

from datetime import date
from typing import Final

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.cache import TTLCache
from app.models.facility import Facility
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.schemas.expiry import ExpiryAction, ExpiryRiskItem, ExpiryStatus
from app.services.forecast import _compute_db_fingerprint, get_stockout_risks

_EXPIRY_WINDOW_DAYS: Final[int] = 30
_MIN_TRANSFER_SHELF_DAYS: Final[int] = 7

_STATUS_SORT_ORDER: Final[dict[ExpiryStatus, int]] = {
    "EXPIRED": 0,
    "AT_RISK": 1,
    "EXPIRING_30D": 2,
    "SAFE": 3,
}

_EXPIRY_CACHE: TTLCache[list[ExpiryRiskItem]] = TTLCache(ttl_seconds=300, max_entries=32)


def clear_expiry_cache() -> None:
    """Clear all cached FEFO expiry risk results."""
    _EXPIRY_CACHE.clear()


def classify_expiry_status(days_to_expiry: int, expected_wastage_units: int) -> ExpiryStatus:
    """Classify a batch into EXPIRED, AT_RISK, EXPIRING_30D, or SAFE.

    Args:
        days_to_expiry: Signed days until expiry date (negative if already expired).
        expected_wastage_units: Projected units expiring unused under FEFO.

    Returns:
        ExpiryStatus literal.
    """
    if days_to_expiry < 0:
        return "EXPIRED"
    if expected_wastage_units > 0:
        return "AT_RISK"
    if days_to_expiry <= _EXPIRY_WINDOW_DAYS:
        return "EXPIRING_30D"
    return "SAFE"


def recommend_expiry_action(
    status: ExpiryStatus,
    days_to_expiry: int,
    expected_wastage_units: int,
    has_transfer_target: bool,
) -> tuple[ExpiryAction, str]:
    """Determine recommended operational action and explanation for a batch.

    Args:
        status: Computed ExpiryStatus tier.
        days_to_expiry: Signed days remaining until expiration.
        expected_wastage_units: Units projected to expire unused.
        has_transfer_target: Whether another facility has higher demand or deficit.

    Returns:
        Tuple of (ExpiryAction code, human-readable action summary).
    """
    if status == "EXPIRED":
        return (
            "FLAG_FOR_DISPOSAL",
            "Flag for disposal and quarantine immediately (batch is already past expiry).",
        )
    if status == "AT_RISK":
        if has_transfer_target and days_to_expiry >= _MIN_TRANSFER_SHELF_DAYS:
            return (
                "TRANSFER_TO_HIGHER_DEMAND_FACILITY",
                f"Propose transfer of up to {expected_wastage_units} at-risk units to a "
                "higher-demand or deficit facility (requires human approval).",
            )
        return (
            "DISCOUNT_OR_RETURN_TO_SUPPLIER",
            f"Negotiate supplier return or discount for {expected_wastage_units} units "
            "projected to expire before local consumption.",
        )
    if status == "EXPIRING_30D":
        return (
            "PRIORITIZE_DISPATCH_FIRST",
            f"Prioritize FEFO dispatch first ({days_to_expiry} days left); "
            "expected to be fully consumed if dispensed ahead of newer stock.",
        )
    return (
        "NONE",
        "Within safe consumption horizon under standard FEFO dispatch.",
    )


def _load_batches_frame(session: Session) -> pd.DataFrame:
    """Load all inventory batches for active facilities in a single joined query."""
    rows = session.execute(
        select(
            InventoryBatch.id,
            InventoryBatch.batch_number,
            InventoryBatch.facility_id,
            Facility.code,
            Facility.name,
            InventoryBatch.medicine_id,
            Medicine.sku,
            Medicine.name,
            Medicine.unit_cost,
            InventoryBatch.quantity_on_hand,
            InventoryBatch.expiry_date,
        )
        .join(Facility, InventoryBatch.facility_id == Facility.id)
        .join(Medicine, InventoryBatch.medicine_id == Medicine.id)
        .where(Facility.is_active.is_(True))
        .order_by(
            InventoryBatch.facility_id.asc(),
            InventoryBatch.medicine_id.asc(),
            InventoryBatch.expiry_date.asc(),
            InventoryBatch.batch_number.asc(),
        )
    ).all()
    if not rows:
        return pd.DataFrame(
            columns=[
                "batch_id",
                "batch_number",
                "facility_id",
                "facility_code",
                "facility_name",
                "medicine_id",
                "medicine_sku",
                "medicine_name",
                "unit_cost",
                "quantity_on_hand",
                "expiry_date",
            ]
        )
    return pd.DataFrame(
        rows,
        columns=[
            "batch_id",
            "batch_number",
            "facility_id",
            "facility_code",
            "facility_name",
            "medicine_id",
            "medicine_sku",
            "medicine_name",
            "unit_cost",
            "quantity_on_hand",
            "expiry_date",
        ],
    )


def compute_expiry_risks_frame(
    batches_df: pd.DataFrame,
    forecast_df: pd.DataFrame,
    as_of_date: date,
) -> pd.DataFrame:
    """Compute vectorized FEFO consumption projections and wastage per batch.

    Args:
        batches_df: Batch inventory DataFrame joined with facility/medicine metadata.
        forecast_df: DataFrame with facility_id, medicine_id, forecast_daily_demand,
            and days_until_stockout.
        as_of_date: Anchor date for days_to_expiry calculations.

    Returns:
        DataFrame with FEFO rank, projected consumption, wastage units/value,
        expiry status, and recommended actions.
    """
    if batches_df.empty:
        return pd.DataFrame(
            columns=[
                "batch_id",
                "batch_number",
                "facility_id",
                "facility_code",
                "facility_name",
                "medicine_id",
                "medicine_sku",
                "medicine_name",
                "unit_cost",
                "quantity_on_hand",
                "expiry_date",
                "days_to_expiry",
                "fefo_rank",
                "forecast_daily_demand",
                "projected_consumed_before_expiry",
                "expected_wastage_units",
                "expected_wastage_value",
                "expiry_status",
                "recommended_action",
                "action_summary",
            ]
        )

    df = batches_df.copy()
    expiry_ts = pd.to_datetime(df["expiry_date"])
    df["days_to_expiry"] = (expiry_ts - pd.Timestamp(as_of_date)).dt.days.astype(np.int64)

    if forecast_df.empty:
        df["forecast_daily_demand"] = 0.0
        df["has_transfer_target"] = False
    else:
        fc_small = forecast_df[
            ["facility_id", "medicine_id", "forecast_daily_demand", "days_until_stockout"]
        ].copy()
        fc_small["is_deficit"] = fc_small["days_until_stockout"].notna() & (
            fc_small["days_until_stockout"] < float(_EXPIRY_WINDOW_DAYS)
        )
        med_summary = fc_small.groupby("medicine_id", as_index=False).agg(
            max_demand=("forecast_daily_demand", "max"),
            deficit_count=("is_deficit", "sum"),
        )
        fc_enriched = fc_small.merge(med_summary, on="medicine_id", how="left")
        other_deficit = (
            fc_enriched["deficit_count"] - fc_enriched["is_deficit"].astype(np.int64)
        ) > 0
        higher_peer_demand = fc_enriched["max_demand"] > fc_enriched["forecast_daily_demand"]
        fc_enriched["has_transfer_target"] = other_deficit | higher_peer_demand

        df = df.merge(
            fc_enriched[
                ["facility_id", "medicine_id", "forecast_daily_demand", "has_transfer_target"]
            ],
            on=["facility_id", "medicine_id"],
            how="left",
        )
        df["forecast_daily_demand"] = df["forecast_daily_demand"].fillna(0.0).astype(np.float64)
        df["has_transfer_target"] = df["has_transfer_target"].fillna(False).astype(bool)

    df["fefo_rank"] = 0
    df["projected_consumed_before_expiry"] = 0
    df["expected_wastage_units"] = 0

    expired_mask = df["days_to_expiry"] < 0
    df.loc[expired_mask, "expected_wastage_units"] = df.loc[
        expired_mask, "quantity_on_hand"
    ].astype(np.int64)

    active_mask = ~expired_mask
    if active_mask.any():
        active_df = df.loc[active_mask].sort_values(
            by=["facility_id", "medicine_id", "expiry_date", "batch_number"],
            ascending=[True, True, True, True],
        )
        active_idx = active_df.index.to_numpy()
        grouped = active_df.groupby(["facility_id", "medicine_id"], sort=False)
        ranks = grouped.cumcount().to_numpy() + 1
        group_ids = grouped.ngroup().to_numpy()
        n_groups = int(group_ids.max()) + 1

        qty_arr = active_df["quantity_on_hand"].to_numpy(dtype=np.float64)
        dte_arr = active_df["days_to_expiry"].to_numpy(dtype=np.float64)
        demand_arr = active_df["forecast_daily_demand"].to_numpy(dtype=np.float64)

        consumed_arr = np.zeros(len(active_df), dtype=np.int64)
        wastage_arr = np.zeros(len(active_df), dtype=np.int64)
        t_available = np.zeros(n_groups, dtype=np.float64)

        max_rank = int(ranks.max())
        for rank in range(1, max_rank + 1):
            rmask = ranks == rank
            g_ids = group_ids[rmask]
            d = demand_arr[rmask]
            q = qty_arr[rmask]
            dte = dte_arr[rmask]

            avail_days = np.maximum(0.0, dte - t_available[g_ids])
            max_consumable = np.where(d > 0.0, d * avail_days, 0.0)
            used = np.minimum(q, max_consumable)
            used_int = np.rint(used).astype(np.int64)
            waste_int = np.maximum(0, q.astype(np.int64) - used_int)

            consumed_arr[rmask] = used_int
            wastage_arr[rmask] = waste_int

            safe_d = np.where(d > 0.0, d, 1.0)
            t_available[g_ids] = np.where(
                d > 0.0,
                np.minimum(dte, t_available[g_ids] + used / safe_d),
                dte,
            )

        df.loc[active_idx, "fefo_rank"] = ranks
        df.loc[active_idx, "projected_consumed_before_expiry"] = consumed_arr
        df.loc[active_idx, "expected_wastage_units"] = wastage_arr

    df["expected_wastage_value"] = np.round(
        df["expected_wastage_units"].to_numpy(dtype=np.float64)
        * df["unit_cost"].to_numpy(dtype=np.float64),
        2,
    )

    statuses: list[ExpiryStatus] = [
        classify_expiry_status(int(dte), int(waste))
        for dte, waste in zip(
            df["days_to_expiry"].tolist(),
            df["expected_wastage_units"].tolist(),
            strict=True,
        )
    ]
    actions_and_summaries = [
        recommend_expiry_action(status, int(dte), int(waste), bool(has_target))
        for status, dte, waste, has_target in zip(
            statuses,
            df["days_to_expiry"].tolist(),
            df["expected_wastage_units"].tolist(),
            df["has_transfer_target"].tolist(),
            strict=True,
        )
    ]
    df["expiry_status"] = statuses
    df["recommended_action"] = [pair[0] for pair in actions_and_summaries]
    df["action_summary"] = [pair[1] for pair in actions_and_summaries]
    df["status_order"] = [_STATUS_SORT_ORDER[s] for s in statuses]
    return df


def get_expiry_risks(
    session: Session,
    as_of_date: date | None = None,
    use_cache: bool = True,
) -> list[ExpiryRiskItem]:
    """Compute or retrieve cached FEFO expiry risk assessments for all batches.

    Args:
        session: Active SQLAlchemy Session.
        as_of_date: Optional reference date (defaults to date.today()).
        use_cache: Whether to consult and populate the TTL cache.

    Returns:
        List of ExpiryRiskItem sorted by risk severity and wastage value.
    """
    anchor_date = as_of_date or date.today()
    fingerprint = _compute_db_fingerprint(session)
    cache_key = f"{anchor_date.isoformat()}:{fingerprint}"

    if use_cache:
        cached = _EXPIRY_CACHE.get(cache_key)
        if cached is not None:
            return cached

    batches_df = _load_batches_frame(session)
    if batches_df.empty:
        if use_cache:
            _EXPIRY_CACHE.set(cache_key, [])
        return []

    stockout_items = get_stockout_risks(session, as_of_date=anchor_date, use_cache=use_cache)
    forecast_df = pd.DataFrame(
        [
            {
                "facility_id": item.facility_id,
                "medicine_id": item.medicine_id,
                "forecast_daily_demand": item.forecast_daily_demand,
                "days_until_stockout": item.days_until_stockout,
            }
            for item in stockout_items
        ]
    )

    risk_df = compute_expiry_risks_frame(batches_df, forecast_df, anchor_date)
    risk_df = risk_df.sort_values(
        by=[
            "status_order",
            "expected_wastage_value",
            "days_to_expiry",
            "facility_code",
            "medicine_sku",
            "batch_number",
        ],
        ascending=[True, False, True, True, True, True],
    )

    items = [
        ExpiryRiskItem(
            batch_id=int(b_id),
            batch_number=str(b_num),
            facility_id=int(f_id),
            facility_code=str(f_code),
            facility_name=str(f_name),
            medicine_id=int(m_id),
            medicine_sku=str(m_sku),
            medicine_name=str(m_name),
            unit_cost=round(float(u_cost), 4),
            quantity_on_hand=int(qty),
            expiry_date=exp_dt,
            days_to_expiry=int(dte),
            fefo_rank=int(rank),
            forecast_daily_demand=round(float(demand), 4),
            projected_consumed_before_expiry=int(consumed),
            expected_wastage_units=int(waste_u),
            expected_wastage_value=round(float(waste_v), 2),
            expiry_status=status,
            recommended_action=action,
            action_summary=str(summary),
        )
        for (
            b_id,
            b_num,
            f_id,
            f_code,
            f_name,
            m_id,
            m_sku,
            m_name,
            u_cost,
            qty,
            exp_dt,
            dte,
            rank,
            demand,
            consumed,
            waste_u,
            waste_v,
            status,
            action,
            summary,
        ) in zip(
            risk_df["batch_id"].tolist(),
            risk_df["batch_number"].tolist(),
            risk_df["facility_id"].tolist(),
            risk_df["facility_code"].tolist(),
            risk_df["facility_name"].tolist(),
            risk_df["medicine_id"].tolist(),
            risk_df["medicine_sku"].tolist(),
            risk_df["medicine_name"].tolist(),
            risk_df["unit_cost"].tolist(),
            risk_df["quantity_on_hand"].tolist(),
            risk_df["expiry_date"].tolist(),
            risk_df["days_to_expiry"].tolist(),
            risk_df["fefo_rank"].tolist(),
            risk_df["forecast_daily_demand"].tolist(),
            risk_df["projected_consumed_before_expiry"].tolist(),
            risk_df["expected_wastage_units"].tolist(),
            risk_df["expected_wastage_value"].tolist(),
            risk_df["expiry_status"].tolist(),
            risk_df["recommended_action"].tolist(),
            risk_df["action_summary"].tolist(),
            strict=True,
        )
    ]

    if use_cache:
        _EXPIRY_CACHE.set(cache_key, items)
    return items


def filter_expiry_risks(
    items: list[ExpiryRiskItem],
    facility: str | None = None,
    medicine: str | None = None,
    expiry_status: ExpiryStatus | None = None,
    recommended_action: ExpiryAction | None = None,
) -> list[ExpiryRiskItem]:
    """Filter expiry risk items by facility, medicine, status, and recommended action.

    Args:
        items: Full list of ExpiryRiskItem records.
        facility: Optional facility code or numeric ID string.
        medicine: Optional medicine SKU or numeric ID string.
        expiry_status: Optional ExpiryStatus filter.
        recommended_action: Optional ExpiryAction filter.

    Returns:
        Filtered list preserving original sort order.
    """
    filtered = items
    if facility is not None:
        fac_norm = facility.strip().upper()
        filtered = [
            item
            for item in filtered
            if item.facility_code.upper() == fac_norm or str(item.facility_id) == facility.strip()
        ]
    if medicine is not None:
        med_norm = medicine.strip().upper()
        filtered = [
            item
            for item in filtered
            if item.medicine_sku.upper() == med_norm or str(item.medicine_id) == medicine.strip()
        ]
    if expiry_status is not None:
        filtered = [item for item in filtered if item.expiry_status == expiry_status]
    if recommended_action is not None:
        filtered = [item for item in filtered if item.recommended_action == recommended_action]
    return filtered
