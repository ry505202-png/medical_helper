"""Unit and API tests for Predictive Stockout forecasting, edge cases, and caching."""

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import create_access_token
from app.core.cache import TTLCache
from app.core.config import Settings
from app.core.database import create_db_engine, create_session_factory, init_db
from app.main import create_app
from app.models.consumption import ConsumptionHistory
from app.models.facility import Facility
from app.models.inventory_batch import InventoryBatch
from app.models.medicine import Medicine
from app.schemas.auth import UserRole
from app.schemas.seed import SeedConfig
from app.services.forecast import (
    classify_risk_level,
    clear_forecast_cache,
    compute_forecasts_frame,
    evaluate_backtest_mape,
    get_stockout_risks,
)
from app.services.seed import seed_database

_ANCHOR_DATE = date(2026, 12, 6)


def _make_session_factory(tmp_path: Path, name: str = "forecast.db") -> sessionmaker[Session]:
    """Create an isolated SQLite database and return its session factory."""
    engine = create_db_engine(f"sqlite:///{(tmp_path / name).as_posix()}")
    init_db(engine)
    return create_session_factory(engine)


def test_classify_risk_level_boundaries() -> None:
    """Verify exact risk thresholds for CRITICAL, HIGH, MEDIUM, LOW, and None."""
    assert classify_risk_level(None) == "LOW"
    assert classify_risk_level(0.0) == "CRITICAL"
    assert classify_risk_level(6.99) == "CRITICAL"
    assert classify_risk_level(7.0) == "HIGH"
    assert classify_risk_level(13.99) == "HIGH"
    assert classify_risk_level(14.0) == "MEDIUM"
    assert classify_risk_level(29.99) == "MEDIUM"
    assert classify_risk_level(30.0) == "LOW"


def test_ttl_cache_store_expire_evict_and_clear(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify TTLCache validation, hit/expiration, capacity eviction, and clear."""
    with pytest.raises(ValueError, match="ttl_seconds"):
        TTLCache[int](ttl_seconds=0)
    with pytest.raises(ValueError, match="max_entries"):
        TTLCache[int](max_entries=0)

    clock = [100.0]
    monkeypatch.setattr("app.core.cache.monotonic", lambda: clock[0])

    cache = TTLCache[str](ttl_seconds=10, max_entries=2)
    assert cache.get("missing") is None

    cache.set("k1", "v1")
    cache.set("k2", "v2")
    assert cache.get("k1") == "v1"

    cache.set("k3", "v3")
    assert cache.get("k1") is None
    assert cache.get("k2") == "v2"
    assert cache.get("k3") == "v3"

    clock[0] = 111.0
    assert cache.get("k2") is None

    cache.set("k4", "v4")
    cache.clear()
    assert cache.get("k4") is None


def test_empty_database_and_empty_dataframe_edge_cases(tmp_path: Path) -> None:
    """Ensure empty tables and empty DataFrames return empty outputs without errors."""
    clear_forecast_cache()
    factory = _make_session_factory(tmp_path, "empty.db")
    with factory() as session:
        assert get_stockout_risks(session, as_of_date=_ANCHOR_DATE) == []

    empty_df = compute_forecasts_frame(pd.DataFrame(), pd.DataFrame(), _ANCHOR_DATE)
    assert empty_df.empty

    empty_bt = evaluate_backtest_mape(pd.DataFrame())
    assert empty_bt.series_evaluated == 0
    assert empty_bt.holt_winters_mape_pct == 0.0


def test_zero_consumption_zero_stock_and_expired_stock_edge_cases(tmp_path: Path) -> None:
    """Verify zero consumption, zero stock, and expired-only stock calculations."""
    clear_forecast_cache()
    factory = _make_session_factory(tmp_path, "edges.db")

    with factory() as session:
        fac = Facility(
            code="FAC-EDGE",
            name="Edge Facility",
            facility_type="CLINIC",
            region="Test",
            latitude=19.0,
            longitude=72.8,
            lead_time_days=3,
            is_active=True,
        )
        med_zero_cons = Medicine(
            sku="MED-ZCONS",
            name="Zero Consumption Med",
            category="General",
            unit="tablet",
            unit_cost=1.0,
            shelf_life_days=365,
            lead_time_days=3,
        )
        med_expired = Medicine(
            sku="MED-EXP",
            name="Expired Stock Med",
            category="General",
            unit="vial",
            unit_cost=2.0,
            shelf_life_days=90,
            lead_time_days=3,
        )
        med_zero_stock = Medicine(
            sku="MED-ZSTK",
            name="Zero Stock Med",
            category="General",
            unit="pack",
            unit_cost=3.0,
            shelf_life_days=180,
            lead_time_days=3,
        )
        session.add_all([fac, med_zero_cons, med_expired, med_zero_stock])
        session.flush()

        # Batch 1: 25 usable units, 0 consumption over 20 days
        session.add(
            InventoryBatch(
                facility_id=fac.id,
                medicine_id=med_zero_cons.id,
                batch_number="B-ZC-1",
                quantity_on_hand=25,
                expiry_date=_ANCHOR_DATE + timedelta(days=60),
                received_at=_ANCHOR_DATE - timedelta(days=30),
            )
        )
        # Batch 2: 50 already-expired units (0 usable) + positive consumption
        session.add(
            InventoryBatch(
                facility_id=fac.id,
                medicine_id=med_expired.id,
                batch_number="B-EXP-1",
                quantity_on_hand=50,
                expiry_date=_ANCHOR_DATE - timedelta(days=2),
                received_at=_ANCHOR_DATE - timedelta(days=95),
            )
        )
        # Batch 3: 0 stock on hand + positive consumption

        for offset in range(20):
            usage_dt = _ANCHOR_DATE - timedelta(days=19 - offset)
            session.add(
                ConsumptionHistory(
                    facility_id=fac.id,
                    medicine_id=med_zero_cons.id,
                    usage_date=usage_dt,
                    quantity_consumed=0,
                )
            )
            session.add(
                ConsumptionHistory(
                    facility_id=fac.id,
                    medicine_id=med_expired.id,
                    usage_date=usage_dt,
                    quantity_consumed=2,
                )
            )
            session.add(
                ConsumptionHistory(
                    facility_id=fac.id,
                    medicine_id=med_zero_stock.id,
                    usage_date=usage_dt,
                    quantity_consumed=3,
                )
            )
        session.commit()

        risks = {item.medicine_sku: item for item in get_stockout_risks(session, _ANCHOR_DATE)}

        zc = risks["MED-ZCONS"]
        assert zc.usable_stock == 25
        assert zc.forecast_daily_demand == 0.0
        assert zc.days_until_stockout is None
        assert zc.stockout_date is None
        assert zc.risk_level == "LOW"

        exp = risks["MED-EXP"]
        assert exp.usable_stock == 0
        assert exp.expired_stock == 50
        assert exp.forecast_daily_demand > 0.0
        assert exp.days_until_stockout == 0.0
        assert exp.stockout_date == _ANCHOR_DATE
        assert exp.risk_level == "CRITICAL"

        zs = risks["MED-ZSTK"]
        assert zs.usable_stock == 0
        assert zs.days_until_stockout == 0.0
        assert zs.risk_level == "CRITICAL"


def test_short_history_moving_average_fallback(tmp_path: Path) -> None:
    """Verify new medicine with <14 days of history falls back to moving average."""
    clear_forecast_cache()
    factory = _make_session_factory(tmp_path, "short.db")

    with factory() as session:
        fac = Facility(
            code="FAC-NEW",
            name="New Clinic",
            facility_type="CLINIC",
            region="North",
            latitude=19.1,
            longitude=72.9,
            lead_time_days=3,
            is_active=True,
        )
        med = Medicine(
            sku="MED-NEW",
            name="Newly Launched Drug",
            category="Respiratory",
            unit="inhaler",
            unit_cost=5.0,
            shelf_life_days=365,
            lead_time_days=5,
        )
        session.add_all([fac, med])
        session.flush()

        session.add(
            InventoryBatch(
                facility_id=fac.id,
                medicine_id=med.id,
                batch_number="B-NEW-1",
                quantity_on_hand=20,
                expiry_date=_ANCHOR_DATE + timedelta(days=90),
                received_at=_ANCHOR_DATE - timedelta(days=6),
            )
        )
        # Only 5 days (< 14) of history: [2, 4, 2, 4, 3] -> mean = 3.0/day
        for offset, qty in enumerate([2, 4, 2, 4, 3]):
            session.add(
                ConsumptionHistory(
                    facility_id=fac.id,
                    medicine_id=med.id,
                    usage_date=_ANCHOR_DATE - timedelta(days=4 - offset),
                    quantity_consumed=qty,
                )
            )
        session.commit()

        risks = get_stockout_risks(session, _ANCHOR_DATE)
        assert len(risks) == 1
        item = risks[0]
        assert item.forecast_method == "moving_average"
        assert item.history_days == 5
        assert item.forecast_daily_demand == pytest.approx(3.0, abs=0.01)
        assert item.days_until_stockout == pytest.approx(20.0 / 3.0, abs=0.05)
        assert item.risk_level == "CRITICAL"
        assert item.demand_p10 < item.forecast_daily_demand < item.demand_p90


def test_golden_scenario_facility_a_medicine_x_stockout_about_4_days(tmp_path: Path) -> None:
    """Verify Facility A / Medicine X forecasts stockout in ~4 days via Holt-Winters."""
    clear_forecast_cache()
    factory = _make_session_factory(tmp_path, "golden_fc.db")

    with factory() as session:
        seed_database(session, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))
        risks = get_stockout_risks(session, _ANCHOR_DATE)
        assert len(risks) == 90

        # Confirm cached second call returns identical list
        cached_risks = get_stockout_risks(session, _ANCHOR_DATE)
        assert cached_risks == risks

        fac_a_x = next(
            item for item in risks if item.facility_code == "FAC-A" and item.medicine_sku == "MED-X"
        )
        assert fac_a_x.forecast_method == "holt_winters"
        assert fac_a_x.usable_stock == 5
        assert fac_a_x.risk_level == "CRITICAL"
        assert fac_a_x.days_until_stockout is not None
        assert 3.0 <= fac_a_x.days_until_stockout <= 5.0
        assert fac_a_x.days_until_stockout_p10 is not None
        assert fac_a_x.days_until_stockout_p90 is not None
        assert (
            fac_a_x.days_until_stockout_p10
            <= fac_a_x.days_until_stockout
            <= fac_a_x.days_until_stockout_p90
        )


def test_backtest_mape_edge_cases_and_simulated_accuracy(tmp_path: Path) -> None:
    """Verify backtest MAPE runs on simulated data and handles short/zero edge cases."""
    short_df = pd.DataFrame(
        {
            "facility_id": [1, 1],
            "medicine_id": [1, 1],
            "usage_date": [_ANCHOR_DATE - timedelta(days=1), _ANCHOR_DATE],
            "quantity_consumed": [2, 3],
        }
    )
    assert evaluate_backtest_mape(short_df).series_evaluated == 0

    zero_dates = [_ANCHOR_DATE - timedelta(days=69 - i) for i in range(70)]
    zero_df = pd.DataFrame(
        {
            "facility_id": [1] * 70,
            "medicine_id": [1] * 70,
            "usage_date": zero_dates,
            "quantity_consumed": [0] * 70,
        }
    )
    zero_bt = evaluate_backtest_mape(zero_df, holdout_days=14, train_end_offset_days=0)
    assert zero_bt.holt_winters_mape_pct == 0.0

    factory = _make_session_factory(tmp_path, "bt.db")
    with factory() as session:
        seed_database(session, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))
        rows = session.query(
            ConsumptionHistory.facility_id,
            ConsumptionHistory.medicine_id,
            ConsumptionHistory.usage_date,
            ConsumptionHistory.quantity_consumed,
        ).all()
        full_df = pd.DataFrame(
            rows,
            columns=["facility_id", "medicine_id", "usage_date", "quantity_consumed"],
        )
        metrics = evaluate_backtest_mape(full_df, holdout_days=28, train_end_offset_days=28)
        assert metrics.series_evaluated == 90
        assert metrics.holdout_days == 28
        assert 0.0 < metrics.holt_winters_mape_pct < 35.0


def test_stockout_risks_endpoint_filtering_pagination_and_validation(tmp_path: Path) -> None:
    """Verify GET /api/v1/stockout-risks filtering, pagination, and 422 validation."""
    clear_forecast_cache()
    db_file = tmp_path / "api_fc.db"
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
            "/api/v1/stockout-risks",
            params={"as_of_date": "2026-12-06", "page": 1, "page_size": 10},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["total"] == 90
        assert body["page"] == 1
        assert body["page_size"] == 10
        assert body["total_pages"] == 9
        assert body["simulated_data_only"] is True
        assert len(body["items"]) == 10

        filtered = test_client.get(
            "/api/v1/stockout-risks",
            params={
                "facility": "FAC-A",
                "medicine": "MED-X",
                "risk_level": "CRITICAL",
                "as_of_date": "2026-12-06",
            },
            headers=auth_headers,
        )
        assert filtered.status_code == 200
        f_body = filtered.json()
        assert f_body["total"] == 1
        item = f_body["items"][0]
        assert item["facility_code"] == "FAC-A"
        assert item["medicine_sku"] == "MED-X"
        assert item["risk_level"] == "CRITICAL"
        assert 3.0 <= item["days_until_stockout"] <= 5.0

        invalid_page = test_client.get(
            "/api/v1/stockout-risks",
            params={"page_size": 250},
            headers=auth_headers,
        )
        assert invalid_page.status_code == 422

        invalid_risk = test_client.get(
            "/api/v1/stockout-risks",
            params={"risk_level": "EXTREME"},
            headers=auth_headers,
        )
        assert invalid_risk.status_code == 422
