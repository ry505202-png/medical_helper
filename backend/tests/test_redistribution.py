"""Unit, property-based (Hypothesis), and API tests for Smart Redistribution."""

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import create_access_token
from app.core.config import Settings
from app.core.database import create_db_engine, create_session_factory, init_db
from app.main import create_app
from app.models.inventory_batch import InventoryBatch
from app.models.transfer import TransferAuditLog
from app.schemas.auth import UserRole
from app.schemas.seed import SeedConfig
from app.services.expiry import clear_expiry_cache
from app.services.forecast import clear_forecast_cache
from app.services.redistribution import (
    RedistributionConstraints,
    generate_transfer_proposals,
    list_persisted_proposals,
    solve_redistribution_matching,
)
from app.services.seed import seed_database

_ANCHOR_DATE = date(2026, 12, 6)


def _make_session_factory(tmp_path: Path, name: str = "redir.db") -> sessionmaker[Session]:
    """Create an isolated SQLite database and return its session factory."""
    engine = create_db_engine(f"sqlite:///{(tmp_path / name).as_posix()}")
    init_db(engine)
    return create_session_factory(engine)


@settings(max_examples=60, deadline=None)
@given(
    n_fac=st.integers(min_value=2, max_value=5),
    stocks=st.lists(st.integers(min_value=0, max_value=200), min_size=5, max_size=5),
    demands=st.lists(
        st.floats(min_value=0.0, max_value=12.0, allow_nan=False, allow_infinity=False),
        min_size=5,
        max_size=5,
    ),
    exp_days=st.lists(st.integers(min_value=-5, max_value=180), min_size=5, max_size=5),
    transit_hours=st.floats(min_value=0.5, max_value=36.0, allow_nan=False, allow_infinity=False),
)
def test_property_constraints_never_violated(
    n_fac: int,
    stocks: list[int],
    demands: list[float],
    exp_days: list[int],
    transit_hours: float,
) -> None:
    """Property test: solver never violates safety stock, shelf life, or quantity bounds."""
    cfg = RedistributionConstraints(
        safety_buffer_days=7,
        target_cover_days=14,
        min_remaining_shelf_life_days=7,
        shortage_threshold_days=14.0,
        max_transit_hours=24.0,
    )

    pair_rows: list[dict[str, object]] = []
    batch_rows: list[dict[str, object]] = []
    batch_qty_by_id: dict[int, int] = {}
    batch_dte_by_id: dict[int, int] = {}
    usable_by_fid: dict[int, int] = {}
    demand_by_fid: dict[int, float] = {}

    for idx in range(n_fac):
        fid = idx + 1
        qty = stocks[idx]
        d = demands[idx]
        dte = exp_days[idx]
        usable = qty if dte >= 0 else 0
        days_out = (usable / d) if d > 0.0 else None
        usable_by_fid[fid] = usable
        demand_by_fid[fid] = d
        pair_rows.append(
            {
                "facility_id": fid,
                "facility_code": f"FAC-{fid}",
                "medicine_id": 1,
                "medicine_sku": "MED-1",
                "unit": "unit",
                "usable_stock": usable,
                "forecast_daily_demand": d,
                "days_until_stockout": days_out,
                "facility_lead_time_days": 3,
                "medicine_lead_time_days": 4,
                "criticality_weight": 4.0,
            }
        )
        if dte >= 0:
            bid = fid * 10
            batch_qty_by_id[bid] = qty
            batch_dte_by_id[bid] = dte
            batch_rows.append(
                {
                    "batch_id": bid,
                    "batch_number": f"B-{fid}",
                    "facility_id": fid,
                    "medicine_id": 1,
                    "quantity_on_hand": qty,
                    "expiry_date": _ANCHOR_DATE + timedelta(days=dte),
                    "days_to_expiry": dte,
                    "expected_wastage_units": max(0, qty - int(d * dte)),
                }
            )

    dist_rows = [
        {
            "from_facility_id": i + 1,
            "to_facility_id": j + 1,
            "distance_km": transit_hours * 30.0,
            "transit_hours": transit_hours,
        }
        for i in range(n_fac)
        for j in range(n_fac)
        if i != j
    ]

    pair_df = pd.DataFrame(pair_rows)
    batches_df = pd.DataFrame(batch_rows)
    distances_df = pd.DataFrame(dist_rows)

    proposals = solve_redistribution_matching(pair_df, batches_df, distances_df, cfg)

    outbound_by_donor: dict[int, int] = {}
    outbound_by_batch: dict[int, int] = {}

    for prop in proposals:
        assert prop.source_facility_id != prop.target_facility_id
        assert prop.quantity > 0
        assert prop.transit_hours <= cfg.max_transit_hours
        min_life = (prop.transit_hours / 24.0) + cfg.min_remaining_shelf_life_days
        assert batch_dte_by_id[prop.batch_id] >= min_life

        outbound_by_donor[prop.source_facility_id] = (
            outbound_by_donor.get(prop.source_facility_id, 0) + prop.quantity
        )
        outbound_by_batch[prop.batch_id] = outbound_by_batch.get(prop.batch_id, 0) + prop.quantity

    for bid, qty_on_hand in batch_qty_by_id.items():
        assert outbound_by_batch.get(bid, 0) <= qty_on_hand

    for fid, usable_val in usable_by_fid.items():
        d = demand_by_fid[fid]
        safety = int(-(-(d * (7 + cfg.safety_buffer_days)) // 1)) if d > 0 else 0
        retained = usable_val - outbound_by_donor.get(fid, 0)
        assert retained >= min(usable_val, safety)


def test_empty_inputs_and_insufficient_donor_stock() -> None:
    """Verify empty inputs return [] and insufficient donor stock strictly caps transfers."""
    assert solve_redistribution_matching(pd.DataFrame(), pd.DataFrame(), pd.DataFrame()) == []

    # Donor has 20 units, safety_stock = ceil(1.0 * (3+4+7)) = 14 -> max surplus = 6
    # Recipient has 0 stock, demand = 2.0 -> deficit = ceil(2.0 * (3+4+14)) = 42
    pair_df = pd.DataFrame(
        [
            {
                "facility_id": 1,
                "facility_code": "DONOR",
                "medicine_id": 1,
                "medicine_sku": "MED-1",
                "unit": "tablet",
                "usable_stock": 20,
                "forecast_daily_demand": 1.0,
                "days_until_stockout": 20.0,
                "facility_lead_time_days": 3,
                "medicine_lead_time_days": 4,
                "criticality_weight": 4.0,
            },
            {
                "facility_id": 2,
                "facility_code": "RECIP",
                "medicine_id": 1,
                "medicine_sku": "MED-1",
                "unit": "tablet",
                "usable_stock": 0,
                "forecast_daily_demand": 2.0,
                "days_until_stockout": 0.0,
                "facility_lead_time_days": 3,
                "medicine_lead_time_days": 4,
                "criticality_weight": 4.0,
            },
        ]
    )
    batches_df = pd.DataFrame(
        [
            {
                "batch_id": 100,
                "batch_number": "B-100",
                "facility_id": 1,
                "medicine_id": 1,
                "quantity_on_hand": 20,
                "expiry_date": _ANCHOR_DATE + timedelta(days=90),
                "days_to_expiry": 90,
                "expected_wastage_units": 0,
            }
        ]
    )
    distances_df = pd.DataFrame(
        [{"from_facility_id": 1, "to_facility_id": 2, "distance_km": 35.0, "transit_hours": 1.25}]
    )

    proposals = solve_redistribution_matching(pair_df, batches_df, distances_df)
    assert len(proposals) == 1
    assert proposals[0].quantity == 6


def test_deterministic_tie_breaking_and_near_expiry_priority() -> None:
    """Verify ties break deterministically by transit hours and near-expiry batches win first."""
    pair_df = pd.DataFrame(
        [
            {
                "facility_id": 1,
                "facility_code": "FAC-B",
                "medicine_id": 1,
                "medicine_sku": "MED-1",
                "unit": "vial",
                "usable_stock": 100,
                "forecast_daily_demand": 1.0,
                "days_until_stockout": 100.0,
                "facility_lead_time_days": 3,
                "medicine_lead_time_days": 4,
                "criticality_weight": 5.0,
            },
            {
                "facility_id": 2,
                "facility_code": "FAC-A",
                "medicine_id": 1,
                "medicine_sku": "MED-1",
                "unit": "vial",
                "usable_stock": 100,
                "forecast_daily_demand": 1.0,
                "days_until_stockout": 100.0,
                "facility_lead_time_days": 3,
                "medicine_lead_time_days": 4,
                "criticality_weight": 5.0,
            },
            {
                "facility_id": 3,
                "facility_code": "FAC-REC",
                "medicine_id": 1,
                "medicine_sku": "MED-1",
                "unit": "vial",
                "usable_stock": 0,
                "forecast_daily_demand": 1.0,
                "days_until_stockout": 0.0,
                "facility_lead_time_days": 3,
                "medicine_lead_time_days": 4,
                "criticality_weight": 5.0,
            },
        ]
    )
    batches_df = pd.DataFrame(
        [
            {
                "batch_id": 1,
                "batch_number": "B-LONG",
                "facility_id": 1,
                "medicine_id": 1,
                "quantity_on_hand": 100,
                "expiry_date": _ANCHOR_DATE + timedelta(days=180),
                "days_to_expiry": 180,
                "expected_wastage_units": 0,
            },
            {
                "batch_id": 2,
                "batch_number": "B-NEAR",
                "facility_id": 2,
                "medicine_id": 1,
                "quantity_on_hand": 100,
                "expiry_date": _ANCHOR_DATE + timedelta(days=25),
                "days_to_expiry": 25,
                "expected_wastage_units": 75,
            },
        ]
    )
    distances_df = pd.DataFrame(
        [
            {
                "from_facility_id": 1,
                "to_facility_id": 3,
                "distance_km": 35.0,
                "transit_hours": 1.25,
            },
            {
                "from_facility_id": 2,
                "to_facility_id": 3,
                "distance_km": 35.0,
                "transit_hours": 1.25,
            },
        ]
    )

    proposals = solve_redistribution_matching(pair_df, batches_df, distances_df)
    assert len(proposals) == 1
    assert proposals[0].source_facility_code == "FAC-A"
    assert proposals[0].batch_number == "B-NEAR"
    assert proposals[0].wastage_avoided > 0


def test_golden_scenario_b_to_a_medicine_x_and_never_auto_executes(tmp_path: Path) -> None:
    """Verify golden B -> A proposals for Medicine X with justified quantity and PENDING state."""
    clear_expiry_cache()
    clear_forecast_cache()
    factory = _make_session_factory(tmp_path, "golden_redir.db")

    with factory() as session:
        seed_database(session, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))
        proposals = generate_transfer_proposals(session, as_of_date=_ANCHOR_DATE)
        assert len(proposals) > 0
        assert all(prop.status == "PENDING" for prop in proposals)

        b_to_a_x = [
            prop
            for prop in proposals
            if prop.source_facility_code == "FAC-B"
            and prop.target_facility_code == "FAC-A"
            and prop.medicine_sku == "MED-X"
        ]
        assert len(b_to_a_x) >= 1
        assert b_to_a_x[0].quantity == 8
        assert b_to_a_x[0].wastage_avoided == 8
        assert b_to_a_x[0].risk_reduced > 0
        assert b_to_a_x[0].transit_hours > 0
        assert "safety stock" in b_to_a_x[0].rationale

        all_to_a_x = [
            prop
            for prop in proposals
            if prop.target_facility_code == "FAC-A" and prop.medicine_sku == "MED-X"
        ]
        assert sum(prop.quantity for prop in all_to_a_x) == 25

        # Ensure batch stock at FAC-B was NOT auto-mutated (still 100 units total)
        fac_b_x_batches = (
            session.execute(
                select(InventoryBatch.quantity_on_hand).where(
                    InventoryBatch.batch_number.like("BATCH-FACB-MEDX-%")
                )
            )
            .scalars()
            .all()
        )
        assert sum(fac_b_x_batches) == 100


def test_transfer_endpoints_role_protection_audit_logging_and_conflicts(tmp_path: Path) -> None:
    """Verify GET /transfer-proposals and role-protected /approve and /reject flows."""
    clear_expiry_cache()
    clear_forecast_cache()
    db_file = tmp_path / "api_redir.db"
    api_settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
    )
    app = create_app(settings=api_settings)

    with TestClient(app) as test_client:
        with app.state.session_factory() as session:
            seed_database(session, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))
        viewer_tok, _ = create_access_token("demo_viewer", UserRole.VIEWER, api_settings)
        pharm_tok, _ = create_access_token("demo_pharmacist", UserRole.PHARMACIST, api_settings)
        approver_tok, _ = create_access_token("demo_approver", UserRole.APPROVER, api_settings)
        viewer_headers = {"Authorization": f"Bearer {viewer_tok}"}
        pharm_headers = {"Authorization": f"Bearer {pharm_tok}"}
        approver_headers = {"Authorization": f"Bearer {approver_tok}"}

        list_resp = test_client.get(
            "/api/v1/transfer-proposals",
            params={
                "source_facility": "FAC-B",
                "target_facility": "FAC-A",
                "medicine": "MED-X",
                "as_of_date": "2026-12-06",
            },
            headers=viewer_headers,
        )
        assert list_resp.status_code == 200
        body = list_resp.json()
        assert body["total"] >= 1
        assert body["auto_execution_disabled"] is True
        assert body["simulated_data_only"] is True
        first_id = body["items"][0]["id"]
        second_id = body["items"][1]["id"] if len(body["items"]) > 1 else None

        # Missing auth token -> 401
        assert test_client.post(f"/api/v1/transfer-proposals/{first_id}/approve").status_code == 401

        # Non-approver roles (viewer & pharmacist) -> 403
        assert (
            test_client.post(
                f"/api/v1/transfer-proposals/{first_id}/approve",
                headers=viewer_headers,
            ).status_code
            == 403
        )
        assert (
            test_client.post(
                f"/api/v1/transfer-proposals/{first_id}/approve",
                headers=pharm_headers,
            ).status_code
            == 403
        )

        # Approver JWT -> 200, audit logged, never auto-executed
        approved = test_client.post(
            f"/api/v1/transfer-proposals/{first_id}/approve",
            headers=approver_headers,
            json={"note": "Urgent shortage relief approved"},
        )
        assert approved.status_code == 200
        app_body = approved.json()
        assert app_body["executed_automatically"] is False
        assert app_body["proposal"]["status"] == "APPROVED"
        assert app_body["proposal"]["reviewed_by"] == "demo_approver"

        # Re-reviewing an already approved proposal -> 409 Conflict
        conflict = test_client.post(
            f"/api/v1/transfer-proposals/{first_id}/reject",
            headers=approver_headers,
        )
        assert conflict.status_code == 409

        # Nonexistent proposal -> 404
        missing = test_client.post(
            "/api/v1/transfer-proposals/999999/approve",
            headers=approver_headers,
        )
        assert missing.status_code == 404

        if second_id is not None:
            rejected = test_client.post(
                f"/api/v1/transfer-proposals/{second_id}/reject",
                headers=approver_headers,
                json={"note": "Alternative supplier shipment arriving"},
            )
            assert rejected.status_code == 200
            assert rejected.json()["proposal"]["status"] == "REJECTED"

        # Regenerating PENDING proposals preserves APPROVED/REJECTED history
        regen = test_client.post(
            "/api/v1/transfer-proposals/generate",
            headers=approver_headers,
            params={"as_of_date": "2026-12-06"},
        )
        assert regen.status_code == 200
        assert regen.json()["approved_count"] == 1

        audit_resp = test_client.get("/api/v1/audit-logs", headers=viewer_headers)
        assert audit_resp.status_code == 200
        assert audit_resp.json()["total"] >= 1

        with app.state.session_factory() as session:
            audit_rows = session.execute(select(TransferAuditLog)).scalars().all()
            assert len(audit_rows) >= 1
            assert audit_rows[0].actor_id == "demo_approver"
            assert audit_rows[0].actor_role == "approver"
            assert audit_rows[0].new_status == "APPROVED"

            persisted = list_persisted_proposals(session, generate_if_empty=False)
            assert any(p.status == "APPROVED" for p in persisted)
            # Confirm inventory batches remain completely untouched
            batches_sum = (
                session.execute(
                    select(InventoryBatch.quantity_on_hand).where(
                        InventoryBatch.batch_number.like("BATCH-FACB-MEDX-%")
                    )
                )
                .scalars()
                .all()
            )
            assert sum(batches_sum) == 100
