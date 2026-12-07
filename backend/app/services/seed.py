"""Deterministic simulated dataset generator for MediSync.

Generates 6 healthcare facilities with a transport distance matrix, 15 essential
medicines, 12 months of daily consumption (weekly seasonality, trend, noise, and
monsoon spike), inventory batches with expiry dates, and a calibrated golden demo
scenario for stockout, expiry, and redistribution intelligence.
"""

from __future__ import annotations

import argparse
import math
import secrets
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Final

import numpy as np
import numpy.typing as npt
import pandas as pd
from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.core.auth import hash_password
from app.core.config import get_settings
from app.core.database import create_db_engine, create_session_factory, init_db
from app.core.logging import configure_logging
from app.models.consumption import ConsumptionHistory
from app.models.facility import Facility, FacilityDistance
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.models.user import User
from app.schemas.auth import UserRole
from app.schemas.seed import GoldenScenarioSnapshot, SeedConfig, SeedSummary

_INSERT_CHUNK_SIZE: Final[int] = 1000
_EARTH_RADIUS_KM: Final[float] = 6371.0
_ROAD_WINDING_FACTOR: Final[float] = 1.25
_AVG_TRANSIT_SPEED_KMPH: Final[float] = 35.0
_WEEKDAY_WEIGHTS: Final[npt.NDArray[np.float64]] = np.array(
    [1.12, 1.15, 1.10, 1.08, 1.05, 0.85, 0.65],
    dtype=np.float64,
)
_GOLDEN_WINDOW_DAYS: Final[int] = 28

# Golden scenario stock: (facility_code, medicine_sku) -> list[(qty, expiry_offset_days)]
_GOLDEN_BATCH_SPECS: Final[dict[tuple[str, str], list[tuple[int, int]]]] = {
    ("FAC-A", "MED-X"): [(5, 45)],
    ("FAC-B", "MED-X"): [(40, 10), (60, 180)],
    ("FAC-C", "MED-X"): [(20, 90)],
    ("FAC-A", "MED-Y"): [(30, 25), (50, 240)],
    ("FAC-B", "MED-Y"): [(10, 120)],
    ("FAC-C", "MED-Y"): [(15, 150)],
    ("FAC-A", "MED-Z"): [(20, 75)],
    ("FAC-B", "MED-Z"): [(15, 60)],
    ("FAC-C", "MED-Z"): [(45, 18), (75, 140)],
}

# Exact repeating daily consumption patterns for the recent golden window
_GOLDEN_RECENT_PATTERNS: Final[dict[tuple[str, str], list[int]]] = {
    ("FAC-A", "MED-X"): [1, 1, 1, 2],  # mean = 1.25/day -> 5 / 1.25 = 4.0 days to stockout
    ("FAC-B", "MED-X"): [1, 2],  # mean = 1.50/day -> 15 used in 10d of 40-unit batch (25 expire)
    ("FAC-C", "MED-X"): [1],  # mean = 1.00/day -> 20 days of supply
    ("FAC-A", "MED-Y"): [1, 2],  # mean = 1.50/day -> 80 units surplus
    ("FAC-B", "MED-Y"): [2],  # mean = 2.00/day -> 10 units = 5 days
    ("FAC-C", "MED-Y"): [1, 2],  # mean = 1.50/day -> 15 units = 10 days
    ("FAC-A", "MED-Z"): [2],  # mean = 2.00/day -> 20 units = 10 days
    ("FAC-B", "MED-Z"): [2],  # mean = 2.00/day -> 15 units = 7.5 days
    ("FAC-C", "MED-Z"): [1, 2],  # mean = 1.50/day -> 120 units surplus with near-expiry batch
}


@dataclass(frozen=True, slots=True)
class FacilitySpec:
    """Static simulated specification for a healthcare facility."""

    code: str
    name: str
    facility_type: str
    region: str
    latitude: float
    longitude: float
    lead_time_days: int
    demand_multiplier: float


@dataclass(frozen=True, slots=True)
class MedicineSpec:
    """Static simulated specification for an essential medicine."""

    sku: str
    name: str
    category: str
    unit: str
    unit_cost: float
    criticality_weight: float
    shelf_life_days: int
    min_shelf_life_days: int
    lead_time_days: int
    base_daily_demand: float
    monsoon_spike: bool


def _build_facility_specs() -> list[FacilitySpec]:
    """Return 6 simulated facilities spanning hospitals, clinics, and PHCs."""
    return [
        FacilitySpec(
            code="FAC-A",
            name="Facility A - Central District Hospital",
            facility_type="HOSPITAL",
            region="Central",
            latitude=19.0760,
            longitude=72.8777,
            lead_time_days=3,
            demand_multiplier=1.6,
        ),
        FacilitySpec(
            code="FAC-B",
            name="Facility B - North Regional Hospital",
            facility_type="HOSPITAL",
            region="North",
            latitude=19.2183,
            longitude=72.9781,
            lead_time_days=4,
            demand_multiplier=1.5,
        ),
        FacilitySpec(
            code="FAC-C",
            name="Facility C - East Community Clinic",
            facility_type="CLINIC",
            region="East",
            latitude=19.1136,
            longitude=72.9083,
            lead_time_days=4,
            demand_multiplier=1.0,
        ),
        FacilitySpec(
            code="FAC-D",
            name="Facility D - West Urban Clinic",
            facility_type="CLINIC",
            region="West",
            latitude=19.0596,
            longitude=72.8295,
            lead_time_days=5,
            demand_multiplier=1.1,
        ),
        FacilitySpec(
            code="FAC-E",
            name="Facility E - South Rural PHC",
            facility_type="PHC",
            region="South",
            latitude=18.9690,
            longitude=72.8205,
            lead_time_days=6,
            demand_multiplier=0.75,
        ),
        FacilitySpec(
            code="FAC-F",
            name="Facility F - Hillside Sub-District PHC",
            facility_type="PHC",
            region="Northeast",
            latitude=19.2813,
            longitude=73.0483,
            lead_time_days=7,
            demand_multiplier=0.7,
        ),
    ]


def _build_medicine_specs() -> list[MedicineSpec]:
    """Return 15 essential medicines with cost, shelf life, and lead time."""
    return [
        MedicineSpec(
            "MED-X",
            "Medicine X - Amoxicillin 500mg",
            "Antibiotics",
            "capsule",
            0.45,
            4.5,
            365,
            30,
            5,
            2.2,
            True,
        ),
        MedicineSpec(
            "MED-Y",
            "Medicine Y - Paracetamol 500mg",
            "Analgesics",
            "tablet",
            0.12,
            3.5,
            730,
            30,
            4,
            3.0,
            False,
        ),
        MedicineSpec(
            "MED-Z",
            "Medicine Z - Insulin Glargine 100IU",
            "Diabetes",
            "vial",
            18.50,
            5.0,
            180,
            45,
            7,
            1.8,
            False,
        ),
        MedicineSpec(
            "MED-04",
            "Azithromycin 250mg",
            "Antibiotics",
            "tablet",
            0.85,
            4.2,
            540,
            30,
            5,
            2.4,
            True,
        ),
        MedicineSpec(
            "MED-05",
            "Ciprofloxacin 500mg",
            "Antibiotics",
            "tablet",
            0.65,
            4.0,
            540,
            30,
            6,
            1.9,
            True,
        ),
        MedicineSpec(
            "MED-06",
            "Ceftriaxone 1g",
            "Antibiotics",
            "vial",
            3.20,
            4.8,
            365,
            30,
            6,
            1.5,
            True,
        ),
        MedicineSpec(
            "MED-07",
            "Oral Rehydration Salts",
            "Gastrointestinal",
            "sachet",
            0.25,
            4.5,
            730,
            30,
            3,
            4.2,
            True,
        ),
        MedicineSpec(
            "MED-08",
            "Artemether-Lumefantrine",
            "Antimalarials",
            "pack",
            2.40,
            4.7,
            540,
            30,
            7,
            1.6,
            True,
        ),
        MedicineSpec(
            "MED-09",
            "Metformin 500mg",
            "Diabetes",
            "tablet",
            0.18,
            3.8,
            730,
            45,
            5,
            3.5,
            False,
        ),
        MedicineSpec(
            "MED-10",
            "Amlodipine 5mg",
            "Cardiovascular",
            "tablet",
            0.22,
            4.0,
            730,
            45,
            5,
            3.1,
            False,
        ),
        MedicineSpec(
            "MED-11",
            "Atorvastatin 20mg",
            "Cardiovascular",
            "tablet",
            0.35,
            3.5,
            730,
            45,
            6,
            2.6,
            False,
        ),
        MedicineSpec(
            "MED-12",
            "Salbutamol Inhaler 100mcg",
            "Respiratory",
            "inhaler",
            4.80,
            4.6,
            365,
            30,
            6,
            1.4,
            False,
        ),
        MedicineSpec(
            "MED-13",
            "Epinephrine 1mg/mL",
            "Emergency",
            "ampoule",
            5.50,
            5.0,
            365,
            45,
            4,
            0.9,
            False,
        ),
        MedicineSpec(
            "MED-14",
            "Oxytocin 10IU",
            "Maternal Health",
            "ampoule",
            1.90,
            5.0,
            270,
            30,
            5,
            1.2,
            False,
        ),
        MedicineSpec(
            "MED-15",
            "Ringer Lactate 500mL",
            "IV Fluids",
            "bag",
            1.45,
            4.2,
            540,
            30,
            4,
            2.8,
            False,
        ),
    ]


def compute_haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute simulated road-adjusted great-circle distance in kilometers.

    Args:
        lat1: Origin latitude in decimal degrees.
        lon1: Origin longitude in decimal degrees.
        lat2: Destination latitude in decimal degrees.
        lon2: Destination longitude in decimal degrees.

    Returns:
        Road-adjusted distance in kilometers rounded to 2 decimals.
    """
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    arc = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return round(_EARTH_RADIUS_KM * arc * _ROAD_WINDING_FACTOR, 2)


def _build_distance_rows(facilities: Sequence[Facility]) -> list[dict[str, object]]:
    """Build directed pairwise distance records for all distinct facility pairs."""
    rows: list[dict[str, object]] = []
    for origin in facilities:
        for dest in facilities:
            if origin.id == dest.id:
                continue
            distance_km = compute_haversine_km(
                origin.latitude,
                origin.longitude,
                dest.latitude,
                dest.longitude,
            )
            transit_hours = round(distance_km / _AVG_TRANSIT_SPEED_KMPH + 0.25, 2)
            rows.append(
                {
                    "from_facility_id": origin.id,
                    "to_facility_id": dest.id,
                    "distance_km": distance_km,
                    "transit_hours": transit_hours,
                }
            )
    return rows


def generate_consumption_frame(
    facilities: Sequence[Facility],
    facility_specs: Sequence[FacilitySpec],
    medicines: Sequence[Medicine],
    medicine_specs: Sequence[MedicineSpec],
    config: SeedConfig,
) -> pd.DataFrame:
    """Generate vectorized daily consumption DataFrame across all facilities and medicines.

    Combines base velocity, weekly seasonality, linear trend, deterministic noise,
    a monsoon seasonal spike for anti-infective/hydration medicines, and calibrated
    recent consumption for the golden demo scenario.

    Args:
        facilities: Persisted Facility ORM records.
        facility_specs: Matching static FacilitySpec sequence.
        medicines: Persisted Medicine ORM records.
        medicine_specs: Matching static MedicineSpec sequence.
        config: Validated SeedConfig parameters.

    Returns:
        DataFrame with columns facility_id, medicine_id, usage_date, quantity_consumed.
    """
    rng = np.random.default_rng(config.random_seed)
    n_fac = len(facilities)
    n_med = len(medicines)
    n_days = config.days_history

    start_date = config.as_of_date - timedelta(days=n_days - 1)
    date_index = pd.date_range(start=start_date, periods=n_days, freq="D")

    fac_mult = np.array([spec.demand_multiplier for spec in facility_specs], dtype=np.float64)
    med_base = np.array([spec.base_daily_demand for spec in medicine_specs], dtype=np.float64)
    base_matrix = np.outer(fac_mult, med_base)[:, :, np.newaxis]

    weekday_factor = _WEEKDAY_WEIGHTS[date_index.day_of_week.to_numpy()][np.newaxis, np.newaxis, :]
    trend_factor = np.linspace(0.92, 1.12, n_days, dtype=np.float64)[np.newaxis, np.newaxis, :]

    months = date_index.month.to_numpy()
    monsoon_curve = np.where(months == 8, 2.25, np.where(np.isin(months, [7, 9]), 1.75, 1.0))
    monsoon_mask = np.array([spec.monsoon_spike for spec in medicine_specs], dtype=bool)
    seasonal_spike = np.where(
        monsoon_mask[np.newaxis, :, np.newaxis],
        monsoon_curve[np.newaxis, np.newaxis, :],
        1.0,
    )

    noise = np.clip(rng.normal(loc=1.0, scale=0.14, size=(n_fac, n_med, n_days)), 0.25, 2.0)
    raw_demand = base_matrix * weekday_factor * trend_factor * seasonal_spike * noise
    quantities = np.maximum(0, np.rint(raw_demand)).astype(np.int64)

    fac_idx_by_code = {fac.code: idx for idx, fac in enumerate(facilities)}
    med_idx_by_sku = {med.sku: idx for idx, med in enumerate(medicines)}
    tail_len = min(_GOLDEN_WINDOW_DAYS, n_days)

    for (fac_code, med_sku), pattern in _GOLDEN_RECENT_PATTERNS.items():
        f_idx = fac_idx_by_code[fac_code]
        m_idx = med_idx_by_sku[med_sku]
        repeated = np.resize(np.array(pattern, dtype=np.int64), tail_len)
        quantities[f_idx, m_idx, -tail_len:] = repeated

    fac_ids = np.array([fac.id for fac in facilities], dtype=np.int64)
    med_ids = np.array([med.id for med in medicines], dtype=np.int64)
    grid_f, grid_m, grid_d = np.meshgrid(
        fac_ids,
        med_ids,
        np.arange(n_days, dtype=np.int64),
        indexing="ij",
    )

    return pd.DataFrame(
        {
            "facility_id": grid_f.ravel(),
            "medicine_id": grid_m.ravel(),
            "usage_date": date_index.date[grid_d.ravel()],
            "quantity_consumed": quantities.ravel(),
        }
    )


def _build_batch_rows(
    facilities: Sequence[Facility],
    facility_specs: Sequence[FacilitySpec],
    medicines: Sequence[Medicine],
    medicine_specs: Sequence[MedicineSpec],
    config: SeedConfig,
) -> list[dict[str, object]]:
    """Build deterministic inventory batch records including the golden demo scenario."""
    rng = np.random.default_rng(config.random_seed + 101)
    now_utc = datetime.now(UTC)
    rows: list[dict[str, object]] = []

    for fac, f_spec in zip(facilities, facility_specs, strict=True):
        for med, m_spec in zip(medicines, medicine_specs, strict=True):
            golden_key = (fac.code, med.sku)
            if golden_key in _GOLDEN_BATCH_SPECS:
                batches = _GOLDEN_BATCH_SPECS[golden_key]
            else:
                daily_est = max(1, round(f_spec.demand_multiplier * m_spec.base_daily_demand))
                days_cover = int(rng.integers(12, 48))
                primary_qty = int(daily_est * days_cover)
                primary_exp = int(rng.integers(45, max(60, m_spec.shelf_life_days)))
                batches = [(primary_qty, primary_exp)]
                if rng.random() < 0.35:
                    secondary_qty = int(daily_est * int(rng.integers(8, 22)))
                    secondary_exp = int(rng.integers(12, 40))
                    batches.append((secondary_qty, secondary_exp))

            for idx, (qty, exp_offset) in enumerate(batches, start=1):
                expiry_dt = config.as_of_date + timedelta(days=exp_offset)
                received_dt = config.as_of_date - timedelta(days=14 + idx * 7)
                batch_code = (
                    f"BATCH-{fac.code.replace('-', '')}-" f"{med.sku.replace('-', '')}-{idx:02d}"
                )
                rows.append(
                    {
                        "facility_id": fac.id,
                        "medicine_id": med.id,
                        "batch_number": batch_code,
                        "quantity_on_hand": qty,
                        "expiry_date": expiry_dt,
                        "received_at": received_dt,
                        "updated_at": now_utc,
                    }
                )
    return rows


def _chunked_insert(
    session: Session,
    table: type[FacilityDistance] | type[InventoryBatch] | type[ConsumptionHistory],
    rows: Sequence[dict[str, object]],
) -> None:
    """Insert dictionaries in bounded parameterized chunks to respect SQLite limits."""
    for start in range(0, len(rows), _INSERT_CHUNK_SIZE):
        chunk = list(rows[start : start + _INSERT_CHUNK_SIZE])
        session.execute(insert(table), chunk)


def _compute_golden_snapshot(
    session: Session,
    config: SeedConfig,
) -> GoldenScenarioSnapshot:
    """Query seeded tables to verify and summarize golden demo scenario metrics."""
    stock_stmt = (
        select(
            Medicine.sku,
            Facility.code,
            func.coalesce(func.sum(InventoryBatch.quantity_on_hand), 0),
        )
        .join(Facility, InventoryBatch.facility_id == Facility.id)
        .join(Medicine, InventoryBatch.medicine_id == Medicine.id)
        .where(
            Facility.code.in_(("FAC-A", "FAC-B", "FAC-C")),
            Medicine.sku.in_(("MED-X", "MED-Y", "MED-Z")),
        )
        .group_by(Medicine.sku, Facility.code)
    )
    stock_map: dict[tuple[str, str], int] = {
        (sku, code): int(qty) for sku, code, qty in session.execute(stock_stmt).all()
    }

    window_start = config.as_of_date - timedelta(days=_GOLDEN_WINDOW_DAYS - 1)
    demand_stmt = (
        select(
            Facility.code,
            func.avg(ConsumptionHistory.quantity_consumed),
        )
        .join(Facility, ConsumptionHistory.facility_id == Facility.id)
        .join(Medicine, ConsumptionHistory.medicine_id == Medicine.id)
        .where(
            Medicine.sku == "MED-X",
            Facility.code.in_(("FAC-A", "FAC-B")),
            ConsumptionHistory.usage_date >= window_start,
            ConsumptionHistory.usage_date <= config.as_of_date,
        )
        .group_by(Facility.code)
    )
    avg_demand = {code: float(avg_val) for code, avg_val in session.execute(demand_stmt).all()}

    fac_a_x_qty = stock_map[("MED-X", "FAC-A")]
    fac_a_x_rate = avg_demand["FAC-A"]
    days_supply_a_x = round(fac_a_x_qty / fac_a_x_rate, 2)

    fac_b_soon_stmt = (
        select(InventoryBatch.quantity_on_hand, InventoryBatch.expiry_date)
        .join(Facility, InventoryBatch.facility_id == Facility.id)
        .join(Medicine, InventoryBatch.medicine_id == Medicine.id)
        .where(Facility.code == "FAC-B", Medicine.sku == "MED-X")
        .order_by(InventoryBatch.expiry_date.asc())
    )
    first_qty, first_expiry = session.execute(fac_b_soon_stmt).first() or (0, config.as_of_date)
    days_to_expiry = max(0, (first_expiry - config.as_of_date).days)
    expected_used = int(round(days_to_expiry * avg_demand["FAC-B"]))
    expiring_unused = max(0, int(first_qty) - expected_used)

    return GoldenScenarioSnapshot(
        medicine_x_stock={code: stock_map[("MED-X", code)] for code in ("FAC-A", "FAC-B", "FAC-C")},
        medicine_y_stock={code: stock_map[("MED-Y", code)] for code in ("FAC-A", "FAC-B", "FAC-C")},
        medicine_z_stock={code: stock_map[("MED-Z", code)] for code in ("FAC-A", "FAC-B", "FAC-C")},
        facility_a_x_days_of_supply=days_supply_a_x,
        facility_b_x_expiring_before_use_units=expiring_unused,
    )


def seed_database(session: Session, config: SeedConfig | None = None) -> SeedSummary:
    """Populate the database with deterministic simulated MediSync data.

    Args:
        session: Active SQLAlchemy Session.
        config: Optional SeedConfig overriding defaults.

    Returns:
        SeedSummary containing created row counts and golden scenario metrics.

    Raises:
        ValueError: If reset is False and facilities already exist in the database.
    """
    active_config = config or SeedConfig()
    if active_config.reset:
        session.execute(delete(ConsumptionHistory))
        session.execute(delete(InventoryBatch))
        session.execute(delete(FacilityDistance))
        session.execute(delete(Medicine))
        session.execute(delete(Facility))
        session.execute(delete(User))
        session.flush()
    else:
        existing = session.execute(select(func.count(Facility.id))).scalar_one()
        if existing > 0:
            raise ValueError("Database already contains seeded facilities; pass reset=True.")

    facility_specs = _build_facility_specs()
    medicine_specs = _build_medicine_specs()

    facilities = [
        Facility(
            code=spec.code,
            name=spec.name,
            facility_type=spec.facility_type,
            region=spec.region,
            latitude=spec.latitude,
            longitude=spec.longitude,
            lead_time_days=spec.lead_time_days,
            is_active=True,
        )
        for spec in facility_specs
    ]
    medicines = [
        Medicine(
            sku=spec.sku,
            name=spec.name,
            category=spec.category,
            unit=spec.unit,
            unit_cost=spec.unit_cost,
            criticality_weight=spec.criticality_weight,
            shelf_life_days=spec.shelf_life_days,
            min_shelf_life_days=spec.min_shelf_life_days,
            lead_time_days=spec.lead_time_days,
        )
        for spec in medicine_specs
    ]

    session.add_all(facilities)
    session.add_all(medicines)
    session.flush()

    distance_rows = _build_distance_rows(facilities)
    _chunked_insert(session, FacilityDistance, distance_rows)

    batch_rows = _build_batch_rows(
        facilities,
        facility_specs,
        medicines,
        medicine_specs,
        active_config,
    )
    _chunked_insert(session, InventoryBatch, batch_rows)

    consumption_df = generate_consumption_frame(
        facilities,
        facility_specs,
        medicines,
        medicine_specs,
        active_config,
    )
    created_at = datetime.now(UTC)
    consumption_rows: list[dict[str, object]] = [
        {
            "facility_id": f_id,
            "medicine_id": m_id,
            "usage_date": u_date,
            "quantity_consumed": qty,
            "created_at": created_at,
        }
        for f_id, m_id, u_date, qty in zip(
            consumption_df["facility_id"].tolist(),
            consumption_df["medicine_id"].tolist(),
            consumption_df["usage_date"].tolist(),
            consumption_df["quantity_consumed"].tolist(),
            strict=True,
        )
    ]
    _chunked_insert(session, ConsumptionHistory, consumption_rows)

    env_demo = get_settings().demo_password
    raw_demo_secret = (
        active_config.demo_password.get_secret_value()
        if active_config.demo_password is not None
        else (env_demo.get_secret_value() if env_demo is not None else secrets.token_urlsafe(16))
    )
    hashed_demo = hash_password(raw_demo_secret)
    demo_users = [
        User(
            username="demo_viewer",
            full_name="Demo Supply Viewer",
            role=UserRole.VIEWER.value,
            password_hash=hashed_demo,
            is_active=True,
        ),
        User(
            username="demo_pharmacist",
            full_name="Demo Clinical Pharmacist",
            role=UserRole.PHARMACIST.value,
            password_hash=hashed_demo,
            is_active=True,
        ),
        User(
            username="demo_approver",
            full_name="Demo Redistribution Approver",
            role=UserRole.APPROVER.value,
            password_hash=hashed_demo,
            is_active=True,
        ),
    ]
    session.add_all(demo_users)
    session.commit()

    from app.services.expiry import clear_expiry_cache
    from app.services.explain import clear_explanation_caches
    from app.services.forecast import clear_forecast_cache

    clear_forecast_cache()
    clear_expiry_cache()
    clear_explanation_caches()

    snapshot = _compute_golden_snapshot(session, active_config)
    return SeedSummary(
        random_seed=active_config.random_seed,
        as_of_date=active_config.as_of_date,
        facilities_created=len(facilities),
        distances_created=len(distance_rows),
        medicines_created=len(medicines),
        batches_created=len(batch_rows),
        consumption_rows_created=len(consumption_rows),
        users_created=len(demo_users),
        golden_scenario=snapshot,
    )


def _parse_cli_args(argv: Sequence[str] | None = None) -> SeedConfig:
    """Parse and validate CLI arguments into a SeedConfig."""
    parser = argparse.ArgumentParser(
        description="Seed MediSync database with deterministic simulated data.",
    )
    parser.add_argument("--seed", type=int, default=42, help="Fixed random seed (default: 42)")
    parser.add_argument(
        "--as-of-date",
        type=date.fromisoformat,
        default=date.today(),
        help="Anchor date in YYYY-MM-DD format (default: today)",
    )
    parser.add_argument(
        "--no-reset",
        action="store_true",
        help="Abort instead of clearing existing seeded records",
    )
    parsed = parser.parse_args(argv)
    return SeedConfig(
        random_seed=parsed.seed,
        as_of_date=parsed.as_of_date,
        reset=not parsed.no_reset,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint invoked by `make seed` or `python -m app.services.seed`.

    Args:
        argv: Optional CLI argument list.

    Returns:
        Process exit code (0 on success).
    """
    settings = get_settings()
    logger = configure_logging(settings.log_level)
    config = _parse_cli_args(argv)

    engine = create_db_engine(settings.database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as session:
            summary = seed_database(session, config)
    finally:
        engine.dispose()

    logger.info(
        "Seeded simulated DB: %s facilities, %s medicines, %s batches, %s consumption rows",
        summary.facilities_created,
        summary.medicines_created,
        summary.batches_created,
        summary.consumption_rows_created,
    )
    print(summary.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
