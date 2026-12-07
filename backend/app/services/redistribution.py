"""Smart Redistribution matching and human-in-the-loop proposal service.

Implements Core Feature 3 (Smart Redistribution).

Solver Choice Justification:
    We use a deterministic **greedy-with-priority transport matching** algorithm
    layered on vectorized pandas/numpy candidate arc scoring rather than continuous
    linear programming (`scipy.optimize.linprog`). Medicine transfers must allocate
    exact integer batch units, enforce strict batch-level FEFO preference (near-expiry
    donor batches first), cap near-expiry transfers by recipient pre-expiry demand,
    and apply deterministic tie-breaking across transit time and batch expiry without
    LP fractional rounding artifacts that could breach donor safety stock.

Safety Guardrail:
    All generated records are PROPOSALS in `PENDING` state requiring explicit human
    approval via role-protected endpoints. Transfers are NEVER auto-executed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Final

import numpy as np
import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.logging import configure_logging
from app.models.facility import Facility, FacilityDistance
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.models.transfer import TransferAuditLog, TransferProposal
from app.schemas.transfer import (
    PaginatedTransferAuditLogResponse,
    ProposalStatus,
    TransferAuditLogItem,
    TransferProposalItem,
    TransferReviewResponse,
)
from app.services.expiry import get_expiry_risks
from app.services.forecast import get_stockout_risks

_AUDIT_LOGGER = configure_logging()

DEFAULT_SAFETY_BUFFER_DAYS: Final[int] = 7
DEFAULT_TARGET_COVER_DAYS: Final[int] = 14
DEFAULT_MIN_REMAINING_SHELF_LIFE_DAYS: Final[int] = 7
DEFAULT_SHORTAGE_THRESHOLD_DAYS: Final[float] = 14.0
DEFAULT_MAX_TRANSIT_HOURS: Final[float] = 24.0


@dataclass(frozen=True, slots=True)
class RedistributionConstraints:
    """Explicit constraint configuration for redistribution matching.

    Attributes:
        safety_buffer_days: Extra days above lead time retained as donor safety stock.
        target_cover_days: Target days above lead time to replenish shortage recipients.
        min_remaining_shelf_life_days: Minimum usable days left after transit at arrival.
        shortage_threshold_days: Recipient days-of-supply threshold triggering deficit.
        max_transit_hours: Maximum permitted inter-facility transit duration in hours.
    """

    safety_buffer_days: int = DEFAULT_SAFETY_BUFFER_DAYS
    target_cover_days: int = DEFAULT_TARGET_COVER_DAYS
    min_remaining_shelf_life_days: int = DEFAULT_MIN_REMAINING_SHELF_LIFE_DAYS
    shortage_threshold_days: float = DEFAULT_SHORTAGE_THRESHOLD_DAYS
    max_transit_hours: float = DEFAULT_MAX_TRANSIT_HOURS


@dataclass(frozen=True, slots=True)
class MatchedProposal:
    """In-memory candidate transfer proposal produced by the matching solver."""

    source_facility_id: int
    source_facility_code: str
    target_facility_id: int
    target_facility_code: str
    medicine_id: int
    medicine_sku: str
    batch_id: int
    batch_number: str
    quantity: int
    transit_hours: float
    distance_km: float
    risk_reduced: float
    wastage_avoided: int
    priority_score: float
    rationale: str


def solve_redistribution_matching(
    pair_state_df: pd.DataFrame,
    batches_df: pd.DataFrame,
    distances_df: pd.DataFrame,
    constraints: RedistributionConstraints | None = None,
) -> list[MatchedProposal]:
    """Solve batch-level surplus-to-shortage redistribution with strict constraints.

    Hard constraints enforced on every emitted proposal:
        1. source_facility_id != target_facility_id
        2. Donor retains safety_stock = ceil(demand * (eff_lead_time + safety_buffer_days))
        3. Batch days_to_expiry >= (transit_hours / 24.0) + min_remaining_shelf_life_days
        4. transit_hours <= max_transit_hours
        5. Sum of proposed units per batch <= batch.quantity_on_hand
        6. Sum of proposed outbound per (donor, medicine) <= donor surplus
        7. Sum of proposed inbound per (recipient, medicine) <= recipient deficit

    Args:
        pair_state_df: Facility-medicine inventory, demand, and lead-time table.
        batches_df: Non-expired donor candidate batches with days_to_expiry and wastage.
        distances_df: Directed inter-facility distance_km and transit_hours table.
        constraints: Optional RedistributionConstraints overrides.

    Returns:
        Deterministic list of MatchedProposal ordered by priority score descending.
    """
    if pair_state_df.empty or batches_df.empty or distances_df.empty:
        return []

    cfg = constraints or RedistributionConstraints()
    state = pair_state_df.copy()

    eff_lead = state["facility_lead_time_days"].to_numpy(dtype=np.float64) + state[
        "medicine_lead_time_days"
    ].to_numpy(dtype=np.float64)
    demand = np.maximum(0.0, state["forecast_daily_demand"].to_numpy(dtype=np.float64))
    usable = np.maximum(0, state["usable_stock"].to_numpy(dtype=np.int64))

    safety_stock = np.where(
        demand > 0.0,
        np.ceil(demand * (eff_lead + float(cfg.safety_buffer_days))).astype(np.int64),
        0,
    )
    target_stock = np.where(
        demand > 0.0,
        np.ceil(demand * (eff_lead + float(cfg.target_cover_days))).astype(np.int64),
        0,
    )
    surplus = np.maximum(0, usable - safety_stock)
    deficit = np.maximum(0, target_stock - usable)

    days_out = state["days_until_stockout"].to_numpy(dtype=np.float64)
    is_shortage = (
        (demand > 0.0)
        & (np.isnan(days_out) | (days_out < cfg.shortage_threshold_days))
        & (deficit > 0)
    )

    state["safety_stock"] = safety_stock
    state["surplus"] = surplus
    state["deficit"] = np.where(is_shortage, deficit, 0)

    donors = state.loc[
        state["surplus"] > 0,
        [
            "facility_id",
            "facility_code",
            "medicine_id",
            "medicine_sku",
            "unit",
            "usable_stock",
            "safety_stock",
            "surplus",
        ],
    ]
    recipients = state.loc[
        state["deficit"] > 0,
        [
            "facility_id",
            "facility_code",
            "medicine_id",
            "forecast_daily_demand",
            "days_until_stockout",
            "criticality_weight",
            "deficit",
        ],
    ]
    if donors.empty or recipients.empty:
        return []

    donor_batches = batches_df.merge(
        donors,
        on=["facility_id", "medicine_id"],
        how="inner",
        suffixes=("", "_donor"),
    )
    donor_batches = donor_batches.loc[
        (donor_batches["quantity_on_hand"] > 0)
        & (donor_batches["days_to_expiry"] >= cfg.min_remaining_shelf_life_days)
    ]
    if donor_batches.empty:
        return []

    candidates = donor_batches.merge(
        recipients,
        on="medicine_id",
        how="inner",
        suffixes=("_src", "_dst"),
    )
    candidates = candidates.loc[candidates["facility_id_src"] != candidates["facility_id_dst"]]
    if candidates.empty:
        return []

    candidates = candidates.merge(
        distances_df,
        left_on=["facility_id_src", "facility_id_dst"],
        right_on=["from_facility_id", "to_facility_id"],
        how="inner",
    )
    if candidates.empty:
        return []

    transit_days = candidates["transit_hours"].to_numpy(dtype=np.float64) / 24.0
    dte = candidates["days_to_expiry"].to_numpy(dtype=np.float64)
    eligible_mask = (
        candidates["transit_hours"].to_numpy(dtype=np.float64) <= cfg.max_transit_hours
    ) & (dte >= transit_days + float(cfg.min_remaining_shelf_life_days))
    candidates = candidates.loc[eligible_mask].copy()
    if candidates.empty:
        return []

    # Score all eligible arcs vectorially.
    rec_days = np.nan_to_num(
        candidates["days_until_stockout"].to_numpy(dtype=np.float64),
        nan=0.0,
    )
    crit = np.clip(candidates["criticality_weight"].to_numpy(dtype=np.float64) / 5.0, 0.2, 1.0)
    shortage_score = (
        40.0 * np.maximum(0.0, 1.0 - rec_days / max(1.0, cfg.shortage_threshold_days)) * crit
    )

    exp_waste = candidates["expected_wastage_units"].to_numpy(dtype=np.float64)
    batch_qty = np.maximum(1.0, candidates["quantity_on_hand"].to_numpy(dtype=np.float64))
    cand_dte = candidates["days_to_expiry"].to_numpy(dtype=np.float64)
    waste_ratio = np.minimum(1.0, exp_waste / batch_qty)
    near_exp_bonus = np.where(cand_dte <= 60.0, 5.0 * (1.0 - cand_dte / 60.0), 0.0)
    wastage_score = np.minimum(35.0, 35.0 * waste_ratio + near_exp_bonus)

    transit_h = candidates["transit_hours"].to_numpy(dtype=np.float64)
    transport_score = 25.0 * np.maximum(0.0, 1.0 - transit_h / max(1.0, cfg.max_transit_hours))
    candidates["priority_score"] = np.round(
        np.minimum(100.0, shortage_score + wastage_score + transport_score),
        2,
    )

    candidates = candidates.sort_values(
        by=[
            "priority_score",
            "transit_hours",
            "days_to_expiry",
            "facility_code_src",
            "facility_code_dst",
            "medicine_sku",
            "batch_number",
        ],
        ascending=[False, True, True, True, True, True, True],
    )

    batch_rem: dict[int, int] = {
        int(bid): int(qty)
        for bid, qty in zip(
            donor_batches["batch_id"].tolist(),
            donor_batches["quantity_on_hand"].tolist(),
            strict=True,
        )
    }
    waste_rem: dict[int, int] = {
        int(bid): int(w)
        for bid, w in zip(
            donor_batches["batch_id"].tolist(),
            donor_batches["expected_wastage_units"].tolist(),
            strict=True,
        )
    }
    donor_surplus_rem: dict[tuple[int, int], int] = {
        (int(fid), int(mid)): int(sur)
        for fid, mid, sur in zip(
            donors["facility_id"].tolist(),
            donors["medicine_id"].tolist(),
            donors["surplus"].tolist(),
            strict=True,
        )
    }
    recipient_deficit_rem: dict[tuple[int, int], int] = {
        (int(fid), int(mid)): int(dfc)
        for fid, mid, dfc in zip(
            recipients["facility_id"].tolist(),
            recipients["medicine_id"].tolist(),
            recipients["deficit"].tolist(),
            strict=True,
        )
    }

    proposals: list[MatchedProposal] = []
    for (
        b_id,
        src_id,
        src_code,
        dst_id,
        dst_code,
        med_id,
        med_sku,
        b_num,
        b_exp,
        unit_name,
        t_hours,
        dist_km,
        rec_demand,
        rec_days_out,
        dte_val,
        usable_src,
        surplus_src,
        safety_src,
        prio_score,
    ) in zip(
        candidates["batch_id"].tolist(),
        candidates["facility_id_src"].tolist(),
        candidates["facility_code_src"].tolist(),
        candidates["facility_id_dst"].tolist(),
        candidates["facility_code_dst"].tolist(),
        candidates["medicine_id"].tolist(),
        candidates["medicine_sku"].tolist(),
        candidates["batch_number"].tolist(),
        candidates["expiry_date"].tolist(),
        candidates["unit"].tolist(),
        candidates["transit_hours"].tolist(),
        candidates["distance_km"].tolist(),
        candidates["forecast_daily_demand"].tolist(),
        candidates["days_until_stockout"].tolist(),
        candidates["days_to_expiry"].tolist(),
        candidates["usable_stock"].tolist(),
        candidates["surplus"].tolist(),
        candidates["safety_stock"].tolist(),
        candidates["priority_score"].tolist(),
        strict=True,
    ):
        b_id_int = int(b_id)
        src_id_int = int(src_id)
        dst_id_int = int(dst_id)
        med_id_int = int(med_id)

        b_avail = batch_rem.get(b_id_int, 0)
        d_avail = donor_surplus_rem.get((src_id_int, med_id_int), 0)
        r_need = recipient_deficit_rem.get((dst_id_int, med_id_int), 0)
        if b_avail <= 0 or d_avail <= 0 or r_need <= 0:
            continue

        t_hours_f = float(t_hours)
        t_days = t_hours_f / 24.0
        rec_demand_f = float(rec_demand)
        rec_existing_days = 0.0 if pd.isna(rec_days_out) else float(rec_days_out)
        usable_window = max(0.0, float(dte_val) - t_days - rec_existing_days)
        pre_expiry_cap = int(math.floor(rec_demand_f * usable_window))
        if pre_expiry_cap <= 0:
            continue

        qty = min(b_avail, d_avail, r_need, pre_expiry_cap)
        if qty <= 0:
            continue

        batch_rem[b_id_int] = b_avail - qty
        donor_surplus_rem[(src_id_int, med_id_int)] = d_avail - qty
        recipient_deficit_rem[(dst_id_int, med_id_int)] = r_need - qty

        w_avail = waste_rem.get(b_id_int, 0)
        wastage_avoided = min(qty, w_avail)
        waste_rem[b_id_int] = w_avail - wastage_avoided

        risk_reduced = round(qty / rec_demand_f, 2) if rec_demand_f > 0.0 else 0.0
        retained_after = int(usable_src) - (
            int(surplus_src) - donor_surplus_rem[(src_id_int, med_id_int)]
        )
        rationale = (
            f"Transfer {qty} {unit_name}(s) of {med_sku} "
            f"(batch {b_num}, exp {b_exp}) from {src_code} "
            f"to {dst_code} ({t_hours_f:.2f}h transit). "
            f"Retains {retained_after} >= {int(safety_src)} safety stock at donor, "
            f"adds +{risk_reduced:.2f}d coverage at recipient, and avoids {wastage_avoided} "
            "expiring unit(s). Requires explicit human approval."
        )

        proposals.append(
            MatchedProposal(
                source_facility_id=src_id_int,
                source_facility_code=str(src_code),
                target_facility_id=dst_id_int,
                target_facility_code=str(dst_code),
                medicine_id=med_id_int,
                medicine_sku=str(med_sku),
                batch_id=b_id_int,
                batch_number=str(b_num),
                quantity=qty,
                transit_hours=round(t_hours_f, 2),
                distance_km=round(float(dist_km), 2),
                risk_reduced=risk_reduced,
                wastage_avoided=wastage_avoided,
                priority_score=float(prio_score),
                rationale=rationale,
            )
        )

    return proposals


def _build_db_matching_inputs(
    session: Session,
    as_of_date: date,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load facility/medicine state, FEFO batch risks, and distance matrix from DB."""
    stockout_items = get_stockout_risks(session, as_of_date=as_of_date)
    expiry_items = get_expiry_risks(session, as_of_date=as_of_date)
    if not stockout_items or not expiry_items:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    fac_meta = {
        fid: int(lt)
        for fid, lt in session.execute(select(Facility.id, Facility.lead_time_days)).all()
    }
    med_meta = {
        mid: (str(unit), int(lt), float(crit))
        for mid, unit, lt, crit in session.execute(
            select(
                Medicine.id,
                Medicine.unit,
                Medicine.lead_time_days,
                Medicine.criticality_weight,
            )
        ).all()
    }
    dist_rows = session.execute(
        select(
            FacilityDistance.from_facility_id,
            FacilityDistance.to_facility_id,
            FacilityDistance.distance_km,
            FacilityDistance.transit_hours,
        )
    ).all()
    if not dist_rows:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    approved_rows = session.execute(
        select(
            TransferProposal.batch_id,
            TransferProposal.source_facility_id,
            TransferProposal.target_facility_id,
            TransferProposal.medicine_id,
            TransferProposal.proposed_quantity,
        ).where(TransferProposal.status == "APPROVED")
    ).all()
    approved_by_batch: dict[int, int] = {}
    approved_outbound: dict[tuple[int, int], int] = {}
    approved_inbound: dict[tuple[int, int], int] = {}
    for b_id, src_id, dst_id, med_id, qty in approved_rows:
        approved_by_batch[b_id] = approved_by_batch.get(b_id, 0) + int(qty)
        approved_outbound[(src_id, med_id)] = approved_outbound.get((src_id, med_id), 0) + int(qty)
        approved_inbound[(dst_id, med_id)] = approved_inbound.get((dst_id, med_id), 0) + int(qty)

    pair_records = []
    for s_item in stockout_items:
        unit, med_lt, crit = med_meta[s_item.medicine_id]
        net_usable = max(
            0,
            s_item.usable_stock
            - approved_outbound.get((s_item.facility_id, s_item.medicine_id), 0)
            + approved_inbound.get((s_item.facility_id, s_item.medicine_id), 0),
        )
        net_days = (
            round(net_usable / s_item.forecast_daily_demand, 2)
            if s_item.forecast_daily_demand > 0.0
            else None
        )
        pair_records.append(
            {
                "facility_id": s_item.facility_id,
                "facility_code": s_item.facility_code,
                "medicine_id": s_item.medicine_id,
                "medicine_sku": s_item.medicine_sku,
                "unit": unit,
                "usable_stock": net_usable,
                "forecast_daily_demand": s_item.forecast_daily_demand,
                "days_until_stockout": net_days,
                "facility_lead_time_days": fac_meta[s_item.facility_id],
                "medicine_lead_time_days": med_lt,
                "criticality_weight": crit,
            }
        )

    batch_records = [
        {
            "batch_id": e_item.batch_id,
            "batch_number": e_item.batch_number,
            "facility_id": e_item.facility_id,
            "medicine_id": e_item.medicine_id,
            "quantity_on_hand": max(
                0,
                e_item.quantity_on_hand - approved_by_batch.get(e_item.batch_id, 0),
            ),
            "expiry_date": e_item.expiry_date,
            "days_to_expiry": e_item.days_to_expiry,
            "expected_wastage_units": e_item.expected_wastage_units,
        }
        for e_item in expiry_items
        if e_item.days_to_expiry >= 0
    ]

    distances_df = pd.DataFrame(
        dist_rows,
        columns=["from_facility_id", "to_facility_id", "distance_km", "transit_hours"],
    )
    return pd.DataFrame(pair_records), pd.DataFrame(batch_records), distances_df


def generate_transfer_proposals(
    session: Session,
    as_of_date: date | None = None,
    constraints: RedistributionConstraints | None = None,
) -> list[TransferProposalItem]:
    """Recompute PENDING redistribution proposals without altering APPROVED/REJECTED ones.

    Args:
        session: Active SQLAlchemy Session.
        as_of_date: Optional reference date (defaults to date.today()).
        constraints: Optional RedistributionConstraints overrides.

    Returns:
        Updated list of all persisted TransferProposalItem records.
    """
    anchor_date = as_of_date or date.today()
    pair_df, batches_df, distances_df = _build_db_matching_inputs(session, anchor_date)
    matched = solve_redistribution_matching(pair_df, batches_df, distances_df, constraints)

    session.execute(delete(TransferProposal).where(TransferProposal.status == "PENDING"))
    for proposal in matched:
        session.add(
            TransferProposal(
                source_facility_id=proposal.source_facility_id,
                target_facility_id=proposal.target_facility_id,
                medicine_id=proposal.medicine_id,
                batch_id=proposal.batch_id,
                proposed_quantity=proposal.quantity,
                transit_hours=proposal.transit_hours,
                distance_km=proposal.distance_km,
                risk_reduced=proposal.risk_reduced,
                wastage_avoided=proposal.wastage_avoided,
                priority_score=proposal.priority_score,
                status="PENDING",
                rationale=proposal.rationale,
            )
        )
    session.commit()
    return list_persisted_proposals(session, generate_if_empty=False, as_of_date=anchor_date)


def _to_proposal_item(
    proposal: TransferProposal,
    fac_lookup: dict[int, tuple[str, str]],
    med_lookup: dict[int, tuple[str, str]],
    batch_lookup: dict[int, tuple[str, date]],
) -> TransferProposalItem:
    """Hydrate a TransferProposal ORM instance into an enriched TransferProposalItem."""
    src_code, src_name = fac_lookup[proposal.source_facility_id]
    dst_code, dst_name = fac_lookup[proposal.target_facility_id]
    med_sku, med_name = med_lookup[proposal.medicine_id]
    batch_num, batch_exp = batch_lookup[proposal.batch_id]
    status_val: ProposalStatus = (
        "APPROVED"
        if proposal.status == "APPROVED"
        else ("REJECTED" if proposal.status == "REJECTED" else "PENDING")
    )
    return TransferProposalItem(
        id=proposal.id,
        source_facility_id=proposal.source_facility_id,
        source_facility_code=src_code,
        source_facility_name=src_name,
        target_facility_id=proposal.target_facility_id,
        target_facility_code=dst_code,
        target_facility_name=dst_name,
        medicine_id=proposal.medicine_id,
        medicine_sku=med_sku,
        medicine_name=med_name,
        batch_id=proposal.batch_id,
        batch_number=batch_num,
        batch_expiry_date=batch_exp,
        quantity=proposal.proposed_quantity,
        transit_hours=proposal.transit_hours,
        distance_km=proposal.distance_km,
        risk_reduced=proposal.risk_reduced,
        wastage_avoided=proposal.wastage_avoided,
        priority_score=proposal.priority_score,
        status=status_val,
        rationale=proposal.rationale,
        reviewed_by=proposal.reviewed_by,
        reviewed_at=proposal.reviewed_at,
        review_note=proposal.review_note,
        created_at=proposal.created_at,
    )


def list_persisted_proposals(
    session: Session,
    generate_if_empty: bool = True,
    as_of_date: date | None = None,
) -> list[TransferProposalItem]:
    """Fetch all persisted transfer proposals in batched queries (no N+1 queries)."""
    total_existing = session.execute(select(func.count(TransferProposal.id))).scalar_one()
    if total_existing == 0 and generate_if_empty:
        return generate_transfer_proposals(session, as_of_date=as_of_date)

    proposals = (
        session.execute(
            select(TransferProposal).order_by(
                TransferProposal.priority_score.desc(),
                TransferProposal.id.asc(),
            )
        )
        .scalars()
        .all()
    )
    if not proposals:
        return []

    fac_lookup = {
        fid: (code, name)
        for fid, code, name in session.execute(
            select(Facility.id, Facility.code, Facility.name)
        ).all()
    }
    med_lookup = {
        mid: (sku, name)
        for mid, sku, name in session.execute(
            select(Medicine.id, Medicine.sku, Medicine.name)
        ).all()
    }
    batch_lookup = {
        bid: (bnum, exp)
        for bid, bnum, exp in session.execute(
            select(InventoryBatch.id, InventoryBatch.batch_number, InventoryBatch.expiry_date)
        ).all()
    }
    return [_to_proposal_item(prop, fac_lookup, med_lookup, batch_lookup) for prop in proposals]


def filter_transfer_proposals(
    items: list[TransferProposalItem],
    status: ProposalStatus | None = None,
    source_facility: str | None = None,
    target_facility: str | None = None,
    medicine: str | None = None,
) -> list[TransferProposalItem]:
    """Filter transfer proposals by status, source/target facility, and medicine."""
    filtered = items
    if status is not None:
        filtered = [item for item in filtered if item.status == status]
    if source_facility is not None:
        norm = source_facility.strip().upper()
        filtered = [
            item
            for item in filtered
            if item.source_facility_code.upper() == norm
            or str(item.source_facility_id) == source_facility.strip()
        ]
    if target_facility is not None:
        norm = target_facility.strip().upper()
        filtered = [
            item
            for item in filtered
            if item.target_facility_code.upper() == norm
            or str(item.target_facility_id) == target_facility.strip()
        ]
    if medicine is not None:
        norm = medicine.strip().upper()
        filtered = [
            item
            for item in filtered
            if item.medicine_sku.upper() == norm or str(item.medicine_id) == medicine.strip()
        ]
    return filtered


class ProposalNotFoundError(LookupError):
    """Raised when a transfer proposal ID does not exist."""


class ProposalStateConflictError(RuntimeError):
    """Raised when attempting to review a proposal that is no longer PENDING."""


def review_transfer_proposal(
    session: Session,
    proposal_id: int,
    decision: ProposalStatus,
    actor_id: str,
    actor_role: str,
    note: str = "",
) -> TransferReviewResponse:
    """Record explicit human approval or rejection for a PENDING transfer proposal.

    Writes an immutable TransferAuditLog entry and emits a safe audit log message.
    Never mutates InventoryBatch quantities automatically.
    """
    if decision not in {"APPROVED", "REJECTED"}:
        raise ValueError("Decision must be APPROVED or REJECTED.")

    proposal = session.get(TransferProposal, proposal_id)
    if proposal is None:
        raise ProposalNotFoundError(f"Transfer proposal {proposal_id} was not found.")
    if proposal.status != "PENDING":
        raise ProposalStateConflictError(
            f"Transfer proposal {proposal_id} is already {proposal.status}."
        )

    previous_status = proposal.status
    now_utc = datetime.now(UTC)
    proposal.status = decision
    proposal.reviewed_by = actor_id
    proposal.reviewed_at = now_utc
    proposal.review_note = note

    audit_entry = TransferAuditLog(
        proposal_id=proposal.id,
        action=decision,
        actor_id=actor_id,
        actor_role=actor_role,
        previous_status=previous_status,
        new_status=decision,
        note=note,
        created_at=now_utc,
    )
    session.add(audit_entry)
    session.commit()
    session.refresh(proposal)
    session.refresh(audit_entry)

    _AUDIT_LOGGER.info(
        "Transfer proposal %s %s by actor=%s role=%s (auto_execute=False)",
        proposal.id,
        decision,
        actor_id,
        actor_role,
    )

    fac_lookup = {
        fid: (code, name)
        for fid, code, name in session.execute(
            select(Facility.id, Facility.code, Facility.name).where(
                Facility.id.in_((proposal.source_facility_id, proposal.target_facility_id))
            )
        ).all()
    }
    med_lookup = {
        mid: (sku, name)
        for mid, sku, name in session.execute(
            select(Medicine.id, Medicine.sku, Medicine.name).where(
                Medicine.id == proposal.medicine_id
            )
        ).all()
    }
    batch_lookup = {
        bid: (bnum, exp)
        for bid, bnum, exp in session.execute(
            select(
                InventoryBatch.id,
                InventoryBatch.batch_number,
                InventoryBatch.expiry_date,
            ).where(InventoryBatch.id == proposal.batch_id)
        ).all()
    }
    hydrated = _to_proposal_item(proposal, fac_lookup, med_lookup, batch_lookup)
    return TransferReviewResponse(
        proposal=hydrated,
        audit_log_id=audit_entry.id,
        executed_automatically=False,
    )


def list_transfer_audit_logs(
    session: Session,
    proposal_id: int | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedTransferAuditLogResponse:
    """Return paginated immutable audit log entries for transfer reviews."""
    base_stmt = select(TransferAuditLog)
    count_stmt = select(func.count(TransferAuditLog.id))
    if proposal_id is not None:
        base_stmt = base_stmt.where(TransferAuditLog.proposal_id == proposal_id)
        count_stmt = count_stmt.where(TransferAuditLog.proposal_id == proposal_id)

    total = int(session.execute(count_stmt).scalar_one())
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    offset = (page - 1) * page_size
    rows = (
        session.execute(
            base_stmt.order_by(TransferAuditLog.id.desc()).offset(offset).limit(page_size)
        )
        .scalars()
        .all()
    )
    items = [
        TransferAuditLogItem(
            id=row.id,
            proposal_id=row.proposal_id,
            action="APPROVED" if row.action == "APPROVED" else "REJECTED",
            actor_id=row.actor_id,
            actor_role=row.actor_role,
            previous_status="PENDING" if row.previous_status == "PENDING" else "APPROVED",
            new_status="APPROVED" if row.new_status == "APPROVED" else "REJECTED",
            note=row.note,
            created_at=row.created_at,
        )
        for row in rows
    ]
    return PaginatedTransferAuditLogResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        simulated_data_only=True,
    )
