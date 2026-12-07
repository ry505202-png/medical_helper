"""Unit tests for deterministic simulated seeding and golden demo scenario."""

from datetime import date, timedelta
from pathlib import Path

import pytest
from pytest import MonkeyPatch
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.database import create_db_engine, create_session_factory, init_db
from app.models.consumption import ConsumptionHistory
from app.models.facility import Facility, FacilityDistance
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.schemas.seed import SeedConfig
from app.services.seed import compute_haversine_km, main, seed_database

_ANCHOR_DATE = date(2026, 12, 6)


def _make_session_factory(tmp_path: Path, name: str = "seed.db") -> sessionmaker[Session]:
    """Create an isolated SQLite database and return its session factory."""
    engine = create_db_engine(f"sqlite:///{(tmp_path / name).as_posix()}")
    init_db(engine)
    return create_session_factory(engine)


def test_seed_creates_expected_counts_and_distance_matrix(tmp_path: Path) -> None:
    """Verify 6 facilities, 30 distance pairs, 15 medicines, and 12 months of history."""
    factory = _make_session_factory(tmp_path)
    config = SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE, days_history=365)

    with factory() as session:
        summary = seed_database(session, config)

        assert summary.facilities_created == 6
        assert summary.distances_created == 30
        assert summary.medicines_created == 15
        assert summary.batches_created >= 90
        assert summary.consumption_rows_created == 6 * 15 * 365

        fac_types = set(session.execute(select(Facility.facility_type)).scalars().all())
        assert fac_types == {"HOSPITAL", "CLINIC", "PHC"}

        dist_rows = session.execute(select(FacilityDistance)).scalars().all()
        assert len(dist_rows) == 30
        assert all(row.distance_km > 0 and row.transit_hours > 0 for row in dist_rows)

        meds = session.execute(select(Medicine)).scalars().all()
        assert len(meds) == 15
        assert all(
            med.unit_cost > 0 and med.shelf_life_days > 0 and med.lead_time_days > 0 for med in meds
        )


def test_seed_is_deterministic_across_runs(tmp_path: Path) -> None:
    """Verify identical random_seed and as_of_date produce identical batches and consumption."""
    factory_one = _make_session_factory(tmp_path, "det1.db")
    factory_two = _make_session_factory(tmp_path, "det2.db")
    config = SeedConfig(random_seed=99, as_of_date=_ANCHOR_DATE, days_history=365)

    with factory_one() as s1, factory_two() as s2:
        sum1 = seed_database(s1, config)
        sum2 = seed_database(s2, config)

        assert sum1.batches_created == sum2.batches_created
        assert sum1.consumption_rows_created == sum2.consumption_rows_created
        assert sum1.golden_scenario == sum2.golden_scenario

        batches1 = s1.execute(
            select(InventoryBatch.batch_number, InventoryBatch.quantity_on_hand).order_by(
                InventoryBatch.batch_number
            )
        ).all()
        batches2 = s2.execute(
            select(InventoryBatch.batch_number, InventoryBatch.quantity_on_hand).order_by(
                InventoryBatch.batch_number
            )
        ).all()
        assert batches1 == batches2

        cons1 = s1.execute(
            select(ConsumptionHistory.usage_date, ConsumptionHistory.quantity_consumed).order_by(
                ConsumptionHistory.facility_id,
                ConsumptionHistory.medicine_id,
                ConsumptionHistory.usage_date,
            )
        ).all()
        cons2 = s2.execute(
            select(ConsumptionHistory.usage_date, ConsumptionHistory.quantity_consumed).order_by(
                ConsumptionHistory.facility_id,
                ConsumptionHistory.medicine_id,
                ConsumptionHistory.usage_date,
            )
        ).all()
        assert cons1 == cons2


def test_golden_demo_scenario_exact_quantities_and_risk_dynamics(tmp_path: Path) -> None:
    """Prove exact golden scenario stock numbers, 4-day stockout on A/X, and B/X expiry."""
    factory = _make_session_factory(tmp_path, "golden.db")
    config = SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE)

    with factory() as session:
        summary = seed_database(session, config)

        assert summary.golden_scenario.medicine_x_stock == {
            "FAC-A": 5,
            "FAC-B": 100,
            "FAC-C": 20,
        }
        assert summary.golden_scenario.medicine_y_stock == {
            "FAC-A": 80,
            "FAC-B": 10,
            "FAC-C": 15,
        }
        assert summary.golden_scenario.medicine_z_stock == {
            "FAC-A": 20,
            "FAC-B": 15,
            "FAC-C": 120,
        }

        # Facility A has 5 units of X and consumes 1.25/day -> 4.0 days to stockout
        assert summary.golden_scenario.facility_a_x_days_of_supply == pytest.approx(4.0, abs=0.1)

        # Facility B has 100 units of X with a near-expiry batch expiring before full use
        assert summary.golden_scenario.facility_b_x_expiring_before_use_units > 0

        # Direct SQL verification of batch totals
        rows = session.execute(
            select(
                Medicine.sku,
                Facility.code,
                func.sum(InventoryBatch.quantity_on_hand),
            )
            .join(Facility, InventoryBatch.facility_id == Facility.id)
            .join(Medicine, InventoryBatch.medicine_id == Medicine.id)
            .where(
                Facility.code.in_(("FAC-A", "FAC-B", "FAC-C")),
                Medicine.sku.in_(("MED-X", "MED-Y", "MED-Z")),
            )
            .group_by(Medicine.sku, Facility.code)
        ).all()
        totals = {(sku, code): int(qty) for sku, code, qty in rows}
        assert totals[("MED-X", "FAC-A")] == 5
        assert totals[("MED-X", "FAC-B")] == 100
        assert totals[("MED-X", "FAC-C")] == 20
        assert totals[("MED-Y", "FAC-A")] == 80
        assert totals[("MED-Y", "FAC-B")] == 10
        assert totals[("MED-Y", "FAC-C")] == 15
        assert totals[("MED-Z", "FAC-A")] == 20
        assert totals[("MED-Z", "FAC-B")] == 15
        assert totals[("MED-Z", "FAC-C")] == 120


def test_consumption_exhibits_monsoon_spike_for_antibiotics(tmp_path: Path) -> None:
    """Verify antibiotics show a measurable seasonal spike during July-September."""
    factory = _make_session_factory(tmp_path, "spike.db")
    config = SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE)

    with factory() as session:
        seed_database(session, config)

        med_04 = session.execute(select(Medicine).where(Medicine.sku == "MED-04")).scalar_one()
        records = session.execute(
            select(ConsumptionHistory.usage_date, ConsumptionHistory.quantity_consumed).where(
                ConsumptionHistory.medicine_id == med_04.id
            )
        ).all()

        monsoon_vals = [qty for dt, qty in records if dt.month in {7, 8, 9}]
        baseline_vals = [
            qty
            for dt, qty in records
            if dt.month not in {7, 8, 9} and dt < _ANCHOR_DATE - timedelta(days=30)
        ]

        monsoon_mean = sum(monsoon_vals) / len(monsoon_vals)
        baseline_mean = sum(baseline_vals) / len(baseline_vals)
        assert monsoon_mean > baseline_mean * 1.4


def test_seed_reset_and_no_reset_guard(tmp_path: Path) -> None:
    """Verify reset=False raises when already seeded, while reset=True replaces cleanly."""
    factory = _make_session_factory(tmp_path, "reset.db")
    with factory() as session:
        seed_database(session, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))
        with pytest.raises(ValueError, match="already contains seeded facilities"):
            seed_database(session, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE, reset=False))

        reseeded = seed_database(session, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))
        assert reseeded.facilities_created == 6


def test_seed_cli_main_runs_against_configured_database(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    """Verify CLI main entrypoint seeds the database and returns exit code 0."""
    db_path = tmp_path / "cli_seed.db"
    cli_settings = Settings(database_url=f"sqlite:///{db_path.as_posix()}")
    monkeypatch.setattr("app.services.seed.get_settings", lambda: cli_settings)

    exit_code = main(["--seed", "42", "--as-of-date", "2026-12-06"])
    assert exit_code == 0

    engine = create_db_engine(cli_settings.database_url)
    factory = create_session_factory(engine)
    with factory() as session:
        assert session.execute(select(func.count(Facility.id))).scalar_one() == 6
    engine.dispose()


def test_compute_haversine_km_symmetric_and_zero_for_same_point() -> None:
    """Verify haversine distance is 0 at identical coordinates and positive otherwise."""
    assert compute_haversine_km(19.0760, 72.8777, 19.0760, 72.8777) == 0.0
    d_ab = compute_haversine_km(19.0760, 72.8777, 19.2183, 72.9781)
    d_ba = compute_haversine_km(19.2183, 72.9781, 19.0760, 72.8777)
    assert d_ab > 0.0
    assert d_ab == d_ba
