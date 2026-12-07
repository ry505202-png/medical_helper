"""Unit and API tests for Procurement Planning, lead-time edges, and double-counting."""

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import create_access_token
from app.core.config import Settings
from app.core.database import create_db_engine, create_session_factory, init_db
from app.main import create_app
from app.models.consumption import ConsumptionHistory
from app.models.facility import Facility
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.models.procurement import ProcurementRecommendation
from app.models.transfer import TransferProposal
from app.schemas.auth import UserRole
from app.schemas.seed import SeedConfig
from app.services.expiry import clear_expiry_cache
from app.services.forecast import clear_forecast_cache
from app.services.procurement import (
    compute_procurement_frame,
    get_procurement_recommendations,
    service_level_z_score,
)
from app.services.seed import seed_database

_ANCHOR_DATE = date(2026, 12, 6)


def _make_session_factory(tmp_path: Path, name: str = "proc.db") -> sessionmaker[Session]:
    """Create an isolated SQLite database and return its session factory."""
    engine = create_db_engine(f"sqlite:///{(tmp_path / name).as_posix()}")
    init_db(engine)
    return create_session_factory(engine)


def test_service_level_z_score_and_empty_inputs(tmp_path: Path) -> None:
    """Verify service level z-scores, bounds errors, and empty DB/DataFrame handling."""
    assert service_level_z_score(0.95) == pytest.approx(1.64485, abs=0.001)
    assert service_level_z_score(0.99) > service_level_z_score(0.95)
    with pytest.raises(ValueError, match="service_level"):
        service_level_z_score(0.50)
    with pytest.raises(ValueError, match="service_level"):
        service_level_z_score(1.0)

    assert compute_procurement_frame(pd.DataFrame(), _ANCHOR_DATE).empty

    clear_expiry_cache()
    clear_forecast_cache()
    factory = _make_session_factory(tmp_path, "empty_proc.db")
    with factory() as session:
        assert get_procurement_recommendations(session, as_of_date=_ANCHOR_DATE) == []


def test_lead_time_edge_cases_and_zero_demand() -> None:
    """Verify 0-day lead time, long 30-day lead time, and zero consumption handling."""
    state_df = pd.DataFrame(
        [
            # Case 1: 0 lead time, 0 stock, positive demand -> triggers review-period order
            {
                "facility_id": 1,
                "facility_code": "FAC-ZLT0",
                "facility_name": "Zero LT Empty Stock",
                "medicine_id": 1,
                "medicine_sku": "MED-1",
                "medicine_name": "Med 1",
                "unit": "tablet",
                "unit_cost": 1.0,
                "effective_lead_time_days": 0,
                "forecast_daily_demand": 2.0,
                "demand_std": 0.5,
                "usable_stock": 0,
                "redistributed_inbound_units": 0,
                "redistributed_outbound_units": 0,
                "open_ordered_units": 0,
            },
            # Case 2: 0 lead time, positive stock (10 > ROP 0) -> no immediate order
            {
                "facility_id": 2,
                "facility_code": "FAC-ZLT1",
                "facility_name": "Zero LT Covered",
                "medicine_id": 1,
                "medicine_sku": "MED-1",
                "medicine_name": "Med 1",
                "unit": "tablet",
                "unit_cost": 1.0,
                "effective_lead_time_days": 0,
                "forecast_daily_demand": 2.0,
                "demand_std": 0.5,
                "usable_stock": 10,
                "redistributed_inbound_units": 0,
                "redistributed_outbound_units": 0,
                "open_ordered_units": 0,
            },
            # Case 3: Long 30-day lead time -> ROP >= 60, stock 30 triggers CRITICAL breach
            {
                "facility_id": 3,
                "facility_code": "FAC-LONG",
                "facility_name": "Long LT Facility",
                "medicine_id": 2,
                "medicine_sku": "MED-2",
                "medicine_name": "Med 2",
                "unit": "vial",
                "unit_cost": 10.0,
                "effective_lead_time_days": 30,
                "forecast_daily_demand": 2.0,
                "demand_std": 0.8,
                "usable_stock": 30,
                "redistributed_inbound_units": 0,
                "redistributed_outbound_units": 0,
                "open_ordered_units": 0,
            },
            # Case 4: Zero demand with 0 stock -> never recommend procurement
            {
                "facility_id": 4,
                "facility_code": "FAC-ZDEM",
                "facility_name": "Zero Demand",
                "medicine_id": 3,
                "medicine_sku": "MED-3",
                "medicine_name": "Med 3",
                "unit": "box",
                "unit_cost": 5.0,
                "effective_lead_time_days": 7,
                "forecast_daily_demand": 0.0,
                "demand_std": 0.0,
                "usable_stock": 0,
                "redistributed_inbound_units": 0,
                "redistributed_outbound_units": 0,
                "open_ordered_units": 0,
            },
        ]
    )

    plan = compute_procurement_frame(state_df, _ANCHOR_DATE, service_level=0.95)
    by_code = {str(row["facility_code"]): row for _, row in plan.iterrows()}

    assert set(by_code.keys()) == {"FAC-ZLT0", "FAC-LONG"}

    zlt = by_code["FAC-ZLT0"]
    assert int(zlt["reorder_point"]) == 0
    assert int(zlt["safety_stock_units"]) == 0
    assert int(zlt["recommended_order_quantity"]) == 28
    assert zlt["urgency"] == "CRITICAL"

    long_lt = by_code["FAC-LONG"]
    assert float(long_lt["lead_time_demand"]) == pytest.approx(60.0)
    assert int(long_lt["safety_stock_units"]) > 0
    assert int(long_lt["reorder_point"]) > 60
    assert long_lt["urgency"] == "CRITICAL"
    assert long_lt["reason_code"] == "LEAD_TIME_BREACH_IMMEDIATE_ORDER"
    assert float(long_lt["estimated_cost"]) == pytest.approx(
        int(long_lt["recommended_order_quantity"]) * 10.0
    )


def test_double_counting_prevention_across_redistribution_and_open_orders(
    tmp_path: Path,
) -> None:
    """Verify procurement deducts active redistribution & ORDERED POs, ignoring REJECTED."""
    clear_expiry_cache()
    clear_forecast_cache()
    factory = _make_session_factory(tmp_path, "double_count.db")

    with factory() as session:
        donor = Facility(
            code="FAC-DON",
            name="Donor",
            facility_type="HOSPITAL",
            region="North",
            latitude=19.2,
            longitude=72.9,
            lead_time_days=3,
            is_active=True,
        )
        recip = Facility(
            code="FAC-REC",
            name="Recipient",
            facility_type="CLINIC",
            region="Central",
            latitude=19.0,
            longitude=72.8,
            lead_time_days=3,
            is_active=True,
        )
        med = Medicine(
            sku="MED-DC",
            name="Double Count Guard Drug",
            category="Antibiotics",
            unit="vial",
            unit_cost=4.0,
            shelf_life_days=365,
            lead_time_days=4,
        )
        session.add_all([donor, recip, med])
        session.flush()

        batch = InventoryBatch(
            facility_id=donor.id,
            medicine_id=med.id,
            batch_number="B-DON-1",
            quantity_on_hand=80,
            expiry_date=_ANCHOR_DATE + timedelta(days=120),
            received_at=_ANCHOR_DATE - timedelta(days=10),
        )
        session.add(batch)
        session.flush()

        for offset in range(20):
            usage_dt = _ANCHOR_DATE - timedelta(days=19 - offset)
            session.add(
                ConsumptionHistory(
                    facility_id=donor.id,
                    medicine_id=med.id,
                    usage_date=usage_dt,
                    quantity_consumed=1,
                )
            )
            session.add(
                ConsumptionHistory(
                    facility_id=recip.id,
                    medicine_id=med.id,
                    usage_date=usage_dt,
                    quantity_consumed=2,
                )
            )

        # Recipient has 0 usable stock, eff_lead = 7 -> ROP >= 14.
        # Add an active PENDING transfer proposal of 10 units to recipient.
        proposal = TransferProposal(
            source_facility_id=donor.id,
            target_facility_id=recip.id,
            medicine_id=med.id,
            batch_id=batch.id,
            proposed_quantity=10,
            transit_hours=1.0,
            distance_km=25.0,
            risk_reduced=5.0,
            wastage_avoided=0,
            priority_score=80.0,
            status="PENDING",
            rationale="Partial relief transfer",
        )
        session.add(proposal)
        session.commit()

        # 1) With 10-unit PENDING transfer: procurement covers ONLY remaining residual shortage
        with_pending = get_procurement_recommendations(session, as_of_date=_ANCHOR_DATE)
        rec_items = [item for item in with_pending if item.facility_code == "FAC-REC"]
        assert len(rec_items) == 1
        partial_qty = rec_items[0].recommended_order_quantity
        assert rec_items[0].redistributed_inbound_units == 10
        assert rec_items[0].net_available_stock == 10
        assert rec_items[0].reason_code == "RESIDUAL_SHORTAGE_AFTER_REDISTRIBUTION"

        # 2) If that transfer proposal is REJECTED, procurement increases by exact 10 units
        proposal.status = "REJECTED"
        session.commit()
        after_reject = get_procurement_recommendations(session, as_of_date=_ANCHOR_DATE)
        rec_after_reject = [item for item in after_reject if item.facility_code == "FAC-REC"]
        assert len(rec_after_reject) == 1
        assert rec_after_reject[0].redistributed_inbound_units == 0
        assert rec_after_reject[0].recommended_order_quantity == partial_qty + 10
        assert rec_after_reject[0].reason_code == "LEAD_TIME_BREACH_IMMEDIATE_ORDER"

        # 3) Once an order is placed (status=ORDERED), re-running prevents duplicate ordering
        session.add(
            ProcurementRecommendation(
                facility_id=recip.id,
                medicine_id=med.id,
                recommended_quantity=partial_qty + 10,
                recommended_order_date=_ANCHOR_DATE,
                estimated_cost=(partial_qty + 10) * 4.0,
                reorder_point=rec_after_reject[0].reorder_point,
                safety_stock_units=rec_after_reject[0].safety_stock_units,
                redistributed_inbound_units=0,
                urgency="CRITICAL",
                reason_code="LEAD_TIME_BREACH_IMMEDIATE_ORDER",
                status="ORDERED",
                rationale="Order placed",
            )
        )
        session.commit()
        after_ordered = get_procurement_recommendations(session, as_of_date=_ANCHOR_DATE)
        assert [item for item in after_ordered if item.facility_code == "FAC-REC"] == []


def test_golden_scenario_and_procurement_endpoint(tmp_path: Path) -> None:
    """Verify golden FAC-A/MED-X is not double-ordered after redistribution and API works."""
    clear_expiry_cache()
    clear_forecast_cache()
    db_file = tmp_path / "api_proc.db"
    api_settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
    )
    app = create_app(settings=api_settings)

    with TestClient(app) as test_client:
        with app.state.session_factory() as session:
            seed_database(session, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))
        token, _ = create_access_token("demo_pharmacist", UserRole.PHARMACIST, api_settings)
        auth_headers = {"Authorization": f"Bearer {token}"}

        resp = test_client.get(
            "/api/v1/procurement-recommendations",
            params={"as_of_date": "2026-12-06", "service_level": 0.95, "page": 1, "page_size": 20},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["simulated_data_only"] is True
        assert body["service_level"] == pytest.approx(0.95)
        assert body["total_estimated_cost"] >= 0.0

        # FAC-A / MED-X receives 25 units via redistribution -> net 30 > ROP -> not double-ordered
        fac_a_med_x = [
            item
            for item in body["items"]
            if item["facility_code"] == "FAC-A" and item["medicine_sku"] == "MED-X"
        ]
        assert fac_a_med_x == []

        # Test query filters & validation
        filtered = test_client.get(
            "/api/v1/procurement-recommendations",
            params={
                "facility": "FAC-D",
                "medicine": "MED-04",
                "urgency": "CRITICAL",
                "reason_code": "BELOW_REORDER_POINT",
                "as_of_date": "2026-12-06",
            },
            headers=auth_headers,
        )
        assert filtered.status_code == 200
        assert filtered.json()["simulated_data_only"] is True

        assert (
            test_client.get(
                "/api/v1/procurement-recommendations",
                params={"service_level": 0.50},
                headers=auth_headers,
            ).status_code
            == 422
        )
        assert (
            test_client.get(
                "/api/v1/procurement-recommendations",
                params={"page": 0},
                headers=auth_headers,
            ).status_code
            == 422
        )
