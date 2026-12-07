"""Unit and API tests for FEFO Expiry Intelligence, edge cases, and golden scenario."""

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
from app.schemas.auth import UserRole
from app.schemas.seed import SeedConfig
from app.services.expiry import (
    classify_expiry_status,
    clear_expiry_cache,
    compute_expiry_risks_frame,
    get_expiry_risks,
)
from app.services.forecast import clear_forecast_cache
from app.services.seed import seed_database

_ANCHOR_DATE = date(2026, 12, 6)


def _make_session_factory(tmp_path: Path, name: str = "expiry.db") -> sessionmaker[Session]:
    """Create an isolated SQLite database and return its session factory."""
    engine = create_db_engine(f"sqlite:///{(tmp_path / name).as_posix()}")
    init_db(engine)
    return create_session_factory(engine)


def test_classify_expiry_status_rules() -> None:
    """Verify EXPIRED, AT_RISK, EXPIRING_30D, and SAFE classification precedence."""
    assert classify_expiry_status(-1, 10) == "EXPIRED"
    assert classify_expiry_status(-1, 0) == "EXPIRED"
    assert classify_expiry_status(10, 5) == "AT_RISK"
    assert classify_expiry_status(45, 5) == "AT_RISK"
    assert classify_expiry_status(15, 0) == "EXPIRING_30D"
    assert classify_expiry_status(30, 0) == "EXPIRING_30D"
    assert classify_expiry_status(31, 0) == "SAFE"


def test_empty_database_and_empty_dataframe_expiry(tmp_path: Path) -> None:
    """Ensure empty DB and empty DataFrames return empty expiry risk outputs."""
    clear_expiry_cache()
    clear_forecast_cache()
    factory = _make_session_factory(tmp_path, "empty_exp.db")

    with factory() as session:
        assert get_expiry_risks(session, as_of_date=_ANCHOR_DATE) == []

    empty_frame = compute_expiry_risks_frame(pd.DataFrame(), pd.DataFrame(), _ANCHOR_DATE)
    assert empty_frame.empty


def test_fefo_ordering_consumes_earliest_batch_first(tmp_path: Path) -> None:
    """Verify FEFO orders batches by expiry_date and prioritizes expiring batch first."""
    clear_expiry_cache()
    clear_forecast_cache()
    factory = _make_session_factory(tmp_path, "fefo.db")

    with factory() as session:
        fac = Facility(
            code="FAC-1",
            name="FEFO Clinic",
            facility_type="CLINIC",
            region="Central",
            latitude=19.0,
            longitude=72.8,
            lead_time_days=3,
            is_active=True,
        )
        med = Medicine(
            sku="MED-1",
            name="Test Antibiotic",
            category="Antibiotics",
            unit="tablet",
            unit_cost=2.0,
            shelf_life_days=180,
            lead_time_days=4,
        )
        session.add_all([fac, med])
        session.flush()

        # Insert later-expiring batch first to verify explicit FEFO sorting by expiry_date
        session.add_all(
            [
                InventoryBatch(
                    facility_id=fac.id,
                    medicine_id=med.id,
                    batch_number="B-LATER",
                    quantity_on_hand=40,
                    expiry_date=_ANCHOR_DATE + timedelta(days=90),
                    received_at=_ANCHOR_DATE - timedelta(days=5),
                ),
                InventoryBatch(
                    facility_id=fac.id,
                    medicine_id=med.id,
                    batch_number="B-SOON",
                    quantity_on_hand=20,
                    expiry_date=_ANCHOR_DATE + timedelta(days=15),
                    received_at=_ANCHOR_DATE - timedelta(days=30),
                ),
            ]
        )
        for offset in range(20):
            session.add(
                ConsumptionHistory(
                    facility_id=fac.id,
                    medicine_id=med.id,
                    usage_date=_ANCHOR_DATE - timedelta(days=19 - offset),
                    quantity_consumed=2,
                )
            )
        session.commit()

        items = {item.batch_number: item for item in get_expiry_risks(session, _ANCHOR_DATE)}

        soon = items["B-SOON"]
        assert soon.fefo_rank == 1
        assert soon.projected_consumed_before_expiry == 20
        assert soon.expected_wastage_units == 0
        assert soon.expiry_status == "EXPIRING_30D"
        assert soon.recommended_action == "PRIORITIZE_DISPATCH_FIRST"

        later = items["B-LATER"]
        assert later.fefo_rank == 2
        assert later.projected_consumed_before_expiry == 40
        assert later.expected_wastage_units == 0
        assert later.expiry_status == "SAFE"
        assert later.recommended_action == "NONE"


def test_expired_zero_stock_zero_consumption_and_return_action_edge_cases(
    tmp_path: Path,
) -> None:
    """Verify already-expired, zero-stock, zero-consumption, and near-expiry supplier return."""
    clear_expiry_cache()
    clear_forecast_cache()
    factory = _make_session_factory(tmp_path, "exp_edges.db")

    with factory() as session:
        fac = Facility(
            code="FAC-EDGE",
            name="Edge Hospital",
            facility_type="HOSPITAL",
            region="South",
            latitude=19.0,
            longitude=72.8,
            lead_time_days=3,
            is_active=True,
        )
        med_exp = Medicine(
            sku="MED-EXP",
            name="Expired Med",
            category="Emergency",
            unit="vial",
            unit_cost=5.0,
            shelf_life_days=90,
            lead_time_days=3,
        )
        med_zcons = Medicine(
            sku="MED-ZCONS",
            name="Zero Demand Med",
            category="General",
            unit="tablet",
            unit_cost=1.5,
            shelf_life_days=180,
            lead_time_days=3,
        )
        med_short = Medicine(
            sku="MED-SHORT",
            name="Short Window Med",
            category="General",
            unit="pack",
            unit_cost=3.0,
            shelf_life_days=90,
            lead_time_days=3,
        )
        session.add_all([fac, med_exp, med_zcons, med_short])
        session.flush()

        session.add_all(
            [
                InventoryBatch(
                    facility_id=fac.id,
                    medicine_id=med_exp.id,
                    batch_number="B-EXPIRED",
                    quantity_on_hand=35,
                    expiry_date=_ANCHOR_DATE - timedelta(days=3),
                    received_at=_ANCHOR_DATE - timedelta(days=93),
                ),
                InventoryBatch(
                    facility_id=fac.id,
                    medicine_id=med_zcons.id,
                    batch_number="B-ZCONS",
                    quantity_on_hand=20,
                    expiry_date=_ANCHOR_DATE + timedelta(days=40),
                    received_at=_ANCHOR_DATE - timedelta(days=10),
                ),
                InventoryBatch(
                    facility_id=fac.id,
                    medicine_id=med_zcons.id,
                    batch_number="B-ZSTK",
                    quantity_on_hand=0,
                    expiry_date=_ANCHOR_DATE + timedelta(days=60),
                    received_at=_ANCHOR_DATE - timedelta(days=5),
                ),
                InventoryBatch(
                    facility_id=fac.id,
                    medicine_id=med_short.id,
                    batch_number="B-SHORT-EXP",
                    quantity_on_hand=30,
                    expiry_date=_ANCHOR_DATE + timedelta(days=4),
                    received_at=_ANCHOR_DATE - timedelta(days=60),
                ),
            ]
        )

        for offset in range(20):
            usage_dt = _ANCHOR_DATE - timedelta(days=19 - offset)
            session.add(
                ConsumptionHistory(
                    facility_id=fac.id,
                    medicine_id=med_zcons.id,
                    usage_date=usage_dt,
                    quantity_consumed=0,
                )
            )
            session.add(
                ConsumptionHistory(
                    facility_id=fac.id,
                    medicine_id=med_short.id,
                    usage_date=usage_dt,
                    quantity_consumed=2,
                )
            )
        session.commit()

        by_batch = {item.batch_number: item for item in get_expiry_risks(session, _ANCHOR_DATE)}

        expired = by_batch["B-EXPIRED"]
        assert expired.days_to_expiry == -3
        assert expired.fefo_rank == 0
        assert expired.projected_consumed_before_expiry == 0
        assert expired.expected_wastage_units == 35
        assert expired.expected_wastage_value == pytest.approx(175.0)
        assert expired.expiry_status == "EXPIRED"
        assert expired.recommended_action == "FLAG_FOR_DISPOSAL"

        zcons = by_batch["B-ZCONS"]
        assert zcons.expected_wastage_units == 20
        assert zcons.expiry_status == "AT_RISK"
        assert zcons.recommended_action == "DISCOUNT_OR_RETURN_TO_SUPPLIER"

        zstk = by_batch["B-ZSTK"]
        assert zstk.expected_wastage_units == 0
        assert zstk.expiry_status == "SAFE"

        short_exp = by_batch["B-SHORT-EXP"]
        # 4 days * 2/day = 8 consumed, 22 wasted, days_to_expiry < 7 -> supplier return
        assert short_exp.expected_wastage_units == 22
        assert short_exp.expiry_status == "AT_RISK"
        assert short_exp.recommended_action == "DISCOUNT_OR_RETURN_TO_SUPPLIER"


def test_golden_scenario_facility_b_medicine_x_flagged_at_risk(tmp_path: Path) -> None:
    """Verify Facility B's expiring Medicine X batch is flagged AT_RISK with transfer advice."""
    clear_expiry_cache()
    clear_forecast_cache()
    factory = _make_session_factory(tmp_path, "golden_exp.db")

    with factory() as session:
        seed_database(session, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))
        items = get_expiry_risks(session, _ANCHOR_DATE)
        assert len(items) == 119

        # Second call verifies cache hit returns identical objects
        assert get_expiry_risks(session, _ANCHOR_DATE) == items

        fac_b_x = sorted(
            [
                item
                for item in items
                if item.facility_code == "FAC-B" and item.medicine_sku == "MED-X"
            ],
            key=lambda x: x.fefo_rank,
        )
        assert len(fac_b_x) == 2

        soon_batch, later_batch = fac_b_x
        assert soon_batch.fefo_rank == 1
        assert soon_batch.quantity_on_hand == 40
        assert soon_batch.days_to_expiry == 10
        assert soon_batch.expected_wastage_units > 0
        assert soon_batch.expected_wastage_value > 0.0
        assert soon_batch.expiry_status == "AT_RISK"
        assert soon_batch.recommended_action == "TRANSFER_TO_HIGHER_DEMAND_FACILITY"

        assert later_batch.fefo_rank == 2
        assert later_batch.quantity_on_hand == 60
        assert later_batch.expected_wastage_units == 0
        assert later_batch.expiry_status == "SAFE"


def test_expiry_risks_endpoint_filters_pagination_and_validation(tmp_path: Path) -> None:
    """Verify GET /api/v1/expiry-risks filtering, wastage totals, pagination, and 422 errors."""
    clear_expiry_cache()
    clear_forecast_cache()
    db_file = tmp_path / "api_exp.db"
    api_settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
    )
    app = create_app(settings=api_settings)

    with TestClient(app) as test_client:
        with app.state.session_factory() as session:
            seed_database(session, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))
        token, _ = create_access_token("demo_viewer", UserRole.VIEWER, api_settings)
        auth_headers = {"Authorization": f"Bearer {token}"}

        resp = test_client.get(
            "/api/v1/expiry-risks",
            params={"as_of_date": "2026-12-06", "page": 1, "page_size": 15},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 119
        assert body["page"] == 1
        assert body["page_size"] == 15
        assert body["simulated_data_only"] is True
        assert body["total_expected_wastage_units"] > 0
        assert len(body["items"]) == 15

        filtered = test_client.get(
            "/api/v1/expiry-risks",
            params={
                "facility": "FAC-B",
                "medicine": "MED-X",
                "expiry_status": "AT_RISK",
                "recommended_action": "TRANSFER_TO_HIGHER_DEMAND_FACILITY",
                "as_of_date": "2026-12-06",
            },
            headers=auth_headers,
        )
        assert filtered.status_code == 200
        f_body = filtered.json()
        assert f_body["total"] == 1
        assert f_body["items"][0]["facility_code"] == "FAC-B"
        assert f_body["items"][0]["medicine_sku"] == "MED-X"
        assert f_body["items"][0]["expiry_status"] == "AT_RISK"

        assert (
            test_client.get(
                "/api/v1/expiry-risks",
                params={"page": 0},
                headers=auth_headers,
            ).status_code
            == 422
        )
        assert (
            test_client.get(
                "/api/v1/expiry-risks",
                params={"expiry_status": "BOGUS"},
                headers=auth_headers,
            ).status_code
            == 422
        )
