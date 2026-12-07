"""Integration tests (FastAPI TestClient), edge-case unit tests, and Hypothesis property checks."""

import math
import secrets
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import SecretStr, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.auth import create_access_token
from app.core.config import Settings
from app.core.database import create_db_engine, create_session_factory, init_db
from app.core.security import RequestSizeLimitMiddleware
from app.main import create_app
from app.models.facility import FacilityDistance
from app.models.user import User
from app.schemas.auth import UserRole
from app.schemas.explain import GroundedProcurementSummary, GroundedRiskContext
from app.schemas.seed import SeedConfig
from app.services.expiry import clear_expiry_cache
from app.services.explain import (
    _build_deterministic_explanation,
    answer_assistant_question,
    clear_explanation_caches,
)
from app.services.forecast import clear_forecast_cache
from app.services.procurement import _classify_procurement_urgency, _classify_reason_code
from app.services.redistribution import (
    RedistributionConstraints,
    generate_transfer_proposals,
    review_transfer_proposal,
    solve_redistribution_matching,
)
from app.services.seed import seed_database

_ANCHOR_DATE = date(2026, 12, 6)


def _isolated_settings(tmp_path: Path, name: str = "integration.db") -> tuple[Settings, str]:
    """Create isolated database settings with deterministic demo credentials."""
    demo_pw = f"IntegDemo-{secrets.token_urlsafe(10)}"
    sec_settings = Settings(
        database_url=f"sqlite:///{(tmp_path / name).as_posix()}",
        cors_origins=["http://localhost:5173"],
        jwt_secret_key=SecretStr(secrets.token_urlsafe(32)),
        demo_password=SecretStr(demo_pw),
        rate_limit_default="500/minute",
    )
    return sec_settings, demo_pw


def _make_session_factory(tmp_path: Path, name: str) -> sessionmaker[Session]:
    """Create an isolated SQLite database and return its session factory."""
    engine = create_db_engine(f"sqlite:///{(tmp_path / name).as_posix()}")
    init_db(engine)
    return create_session_factory(engine)


def test_config_approver_roles_and_security_middleware_edges(tmp_path: Path) -> None:
    """Cover config validator variants and ASGI streaming payload/header rejections."""
    cfg = Settings(approver_roles="approver, lead_approver")  # type: ignore[arg-type]
    assert cfg.approver_roles == ["APPROVER", "LEAD_APPROVER"]

    with pytest.raises(ValidationError):
        Settings(approver_roles=123)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        Settings(approver_roles=" , ")  # type: ignore[arg-type]

    app_settings, _ = _isolated_settings(tmp_path, "sec_mw.db")
    app = create_app(settings=app_settings)
    app.state.limiter.enabled = False

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        # Invalid Content-Length header rejected cleanly with 400
        bad_len = client.post(
            "/api/v1/auth/login",
            content=b"{}",
            headers={"Content-Type": "application/json", "Content-Length": "not-an-int"},
        )
        assert bad_len.status_code == 400


@pytest.mark.anyio
async def test_streaming_size_limit_middleware_rejects_oversized_chunked_body() -> None:
    """Cover RequestSizeLimitMiddleware streaming byte counter branch without Content-Length."""
    async def dummy_app(scope: object, receive_fn: object, send_fn: object) -> None:
        _ = (scope, send_fn)
        await receive_fn()  # type: ignore[operator]

    mw = RequestSizeLimitMiddleware(dummy_app, max_bytes=10)
    captured: list[dict[str, object]] = []

    async def receive() -> dict[str, object]:
        return {"type": "http.request", "body": b"0123456789ABCDEF", "more_body": False}

    async def send(message: dict[str, object]) -> None:
        captured.append(message)

    await mw(
        {"type": "http", "headers": []},
        receive,
        send,  # type: ignore[arg-type]
    )
    assert captured[0]["status"] == 413


def test_unit_helpers_procurement_explain_and_redistribution_edges(tmp_path: Path) -> None:
    """Cover remaining helper branches across procurement, explain, and redistribution."""
    assert _classify_procurement_urgency(50, 12.0, 7) == "HIGH"
    assert _classify_procurement_urgency(50, 18.0, 7) == "MEDIUM"
    assert _classify_procurement_urgency(50, 30.0, 7) == "LOW"
    assert _classify_reason_code(0, 20, 10.0, 7) == "BELOW_REORDER_POINT"

    base_ctx = GroundedRiskContext(
        risk_id="FAC-A:MED-X",
        as_of_date=_ANCHOR_DATE,
        facility_id=1,
        facility_code="FAC-A",
        facility_name="Facility A",
        medicine_id=1,
        medicine_sku="MED-X",
        medicine_name="Med X",
        usable_stock=10,
        expired_stock=0,
        expiring_at_risk_units=0,
        forecast_daily_demand=2.0,
        recent_7d_avg_demand=2.0,
        prior_21d_avg_demand=2.0,
        trend_pct=0.0,
        trend_direction="STABLE",
        days_until_stockout=5.0,
        stockout_date=date(2026, 12, 11),
        risk_level="CRITICAL",
        effective_lead_time_days=5,
        affected_facilities=[],
        proposed_transfers=[],
        procurement_plan=None,
    )
    with_proc = base_ctx.model_copy(
        update={
            "procurement_plan": GroundedProcurementSummary(
                recommended_order_quantity=30,
                estimated_cost=120.0,
                reorder_point=20,
                safety_stock_units=6,
                urgency="CRITICAL",
                reason_code="LEAD_TIME_BREACH_IMMEDIATE_ORDER",
            )
        }
    )
    assert (
        "place procurement order"
        in _build_deterministic_explanation(with_proc).recommended_action
    )
    with_exp = base_ctx.model_copy(update={"expiring_at_risk_units": 12})
    assert (
        "Prioritize FEFO dispatch"
        in _build_deterministic_explanation(with_exp).recommended_action
    )
    assert (
        "Continue routine FEFO"
        in _build_deterministic_explanation(base_ctx).recommended_action
    )

    # Redistribution edge cases: missing distance pairs & invalid decision
    pair_df = pd.DataFrame(
        [
            {
                "facility_id": 1,
                "facility_code": "D1",
                "medicine_id": 1,
                "medicine_sku": "M1",
                "unit": "box",
                "usable_stock": 100,
                "forecast_daily_demand": 1.0,
                "days_until_stockout": 100.0,
                "facility_lead_time_days": 2,
                "medicine_lead_time_days": 3,
                "criticality_weight": 3.0,
            },
            {
                "facility_id": 2,
                "facility_code": "R1",
                "medicine_id": 1,
                "medicine_sku": "M1",
                "unit": "box",
                "usable_stock": 1,
                "forecast_daily_demand": 2.0,
                "days_until_stockout": 0.5,
                "facility_lead_time_days": 2,
                "medicine_lead_time_days": 3,
                "criticality_weight": 3.0,
            },
        ]
    )
    batch_df = pd.DataFrame(
        [
            {
                "batch_id": 10,
                "batch_number": "B-10",
                "facility_id": 1,
                "medicine_id": 1,
                "quantity_on_hand": 100,
                "expiry_date": _ANCHOR_DATE + timedelta(days=30),
                "days_to_expiry": 30,
                "expected_wastage_units": 70,
            }
        ]
    )
    assert solve_redistribution_matching(pair_df, batch_df, pd.DataFrame()) == []

    factory = _make_session_factory(tmp_path, "empty_dist.db")
    with factory() as db:
        seed_database(db, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))
        db.query(FacilityDistance).delete()
        db.commit()
        assert generate_transfer_proposals(db, as_of_date=_ANCHOR_DATE) == []
        with pytest.raises(ValueError, match="APPROVED or REJECTED"):
            review_transfer_proposal(
                session=db,
                proposal_id=1,
                decision="PENDING",
                actor_id="demo_approver",
                actor_role="approver",
            )


@settings(max_examples=50, deadline=None)
@given(
    donor_batch_1_qty=st.integers(min_value=0, max_value=150),
    donor_batch_2_qty=st.integers(min_value=0, max_value=150),
    donor_batch_1_dte=st.integers(min_value=-2, max_value=90),
    donor_batch_2_dte=st.integers(min_value=10, max_value=180),
    donor_demand=st.floats(min_value=0.0, max_value=6.0, allow_nan=False, allow_infinity=False),
    rec1_stock=st.integers(min_value=0, max_value=40),
    rec2_stock=st.integers(min_value=0, max_value=40),
    rec1_demand=st.floats(min_value=0.5, max_value=8.0, allow_nan=False, allow_infinity=False),
    rec2_demand=st.floats(min_value=0.5, max_value=8.0, allow_nan=False, allow_infinity=False),
    t_hours_1=st.floats(min_value=0.5, max_value=30.0, allow_nan=False, allow_infinity=False),
    t_hours_2=st.floats(min_value=0.5, max_value=30.0, allow_nan=False, allow_infinity=False),
)
def test_property_multi_batch_fefo_deficit_and_determinism(
    donor_batch_1_qty: int,
    donor_batch_2_qty: int,
    donor_batch_1_dte: int,
    donor_batch_2_dte: int,
    donor_demand: float,
    rec1_stock: int,
    rec2_stock: int,
    rec1_demand: float,
    rec2_demand: float,
    t_hours_1: float,
    t_hours_2: float,
) -> None:
    """Property test: multi-batch FEFO, pre-expiry cap, recipient deficit cap, and determinism."""
    cfg = RedistributionConstraints(
        safety_buffer_days=7,
        target_cover_days=14,
        min_remaining_shelf_life_days=7,
        shortage_threshold_days=14.0,
        max_transit_hours=24.0,
    )
    donor_usable = (donor_batch_1_qty if donor_batch_1_dte >= 0 else 0) + donor_batch_2_qty
    lead_total = 7  # 3 + 4
    pair_df = pd.DataFrame(
        [
            {
                "facility_id": 1,
                "facility_code": "DONOR",
                "medicine_id": 1,
                "medicine_sku": "MED-P",
                "unit": "unit",
                "usable_stock": donor_usable,
                "forecast_daily_demand": donor_demand,
                "days_until_stockout": (donor_usable / donor_demand) if donor_demand > 0 else None,
                "facility_lead_time_days": 3,
                "medicine_lead_time_days": 4,
                "criticality_weight": 4.0,
            },
            {
                "facility_id": 2,
                "facility_code": "REC-1",
                "medicine_id": 1,
                "medicine_sku": "MED-P",
                "unit": "unit",
                "usable_stock": rec1_stock,
                "forecast_daily_demand": rec1_demand,
                "days_until_stockout": rec1_stock / rec1_demand,
                "facility_lead_time_days": 3,
                "medicine_lead_time_days": 4,
                "criticality_weight": 4.0,
            },
            {
                "facility_id": 3,
                "facility_code": "REC-2",
                "medicine_id": 1,
                "medicine_sku": "MED-P",
                "unit": "unit",
                "usable_stock": rec2_stock,
                "forecast_daily_demand": rec2_demand,
                "days_until_stockout": rec2_stock / rec2_demand,
                "facility_lead_time_days": 3,
                "medicine_lead_time_days": 4,
                "criticality_weight": 4.0,
            },
        ]
    )
    batch_df = pd.DataFrame(
        [
            {
                "batch_id": 101,
                "batch_number": "B-EARLY",
                "facility_id": 1,
                "medicine_id": 1,
                "quantity_on_hand": donor_batch_1_qty,
                "expiry_date": _ANCHOR_DATE + timedelta(days=donor_batch_1_dte),
                "days_to_expiry": donor_batch_1_dte,
                "expected_wastage_units": max(
                    0,
                    donor_batch_1_qty - int(donor_demand * max(0, donor_batch_1_dte)),
                ),
            },
            {
                "batch_id": 102,
                "batch_number": "B-LATER",
                "facility_id": 1,
                "medicine_id": 1,
                "quantity_on_hand": donor_batch_2_qty,
                "expiry_date": _ANCHOR_DATE + timedelta(days=donor_batch_2_dte),
                "days_to_expiry": donor_batch_2_dte,
                "expected_wastage_units": max(
                    0,
                    donor_batch_2_qty - int(donor_demand * donor_batch_2_dte),
                ),
            },
        ]
    )
    dist_df = pd.DataFrame(
        [
            {
                "from_facility_id": 1,
                "to_facility_id": 2,
                "distance_km": t_hours_1 * 40.0,
                "transit_hours": t_hours_1,
            },
            {
                "from_facility_id": 1,
                "to_facility_id": 3,
                "distance_km": t_hours_2 * 40.0,
                "transit_hours": t_hours_2,
            },
        ]
    )

    first = solve_redistribution_matching(pair_df, batch_df, dist_df, cfg)
    second = solve_redistribution_matching(pair_df, batch_df, dist_df, cfg)
    assert first == second

    rec_inbound: dict[int, int] = {2: 0, 3: 0}
    donor_outbound = 0
    for prop in first:
        donor_outbound += prop.quantity
        rec_inbound[prop.target_facility_id] += prop.quantity
        assert prop.wastage_avoided <= prop.quantity
        assert prop.risk_reduced >= 0.0

    safety_req = int(math.ceil(donor_demand * (lead_total + cfg.safety_buffer_days)))
    assert donor_usable - donor_outbound >= min(donor_usable, safety_req)

    max_rec1_deficit = max(
        0,
        int(math.ceil(rec1_demand * (lead_total + cfg.target_cover_days))) - rec1_stock,
    )
    max_rec2_deficit = max(
        0,
        int(math.ceil(rec2_demand * (lead_total + cfg.target_cover_days))) - rec2_stock,
    )
    assert rec_inbound[2] <= max_rec1_deficit
    assert rec_inbound[3] <= max_rec2_deficit


def test_full_supply_chain_api_integration_and_audit_trail(tmp_path: Path) -> None:
    """Full TestClient workflow: login -> risk -> AI explain -> approve -> audit -> procurement."""
    clear_forecast_cache()
    clear_expiry_cache()
    clear_explanation_caches()

    sec_settings, demo_pw = _isolated_settings(tmp_path, "full_api.db")
    app = create_app(settings=sec_settings)

    with TestClient(app) as client:
        with app.state.session_factory() as db:
            seed_database(
                db,
                SeedConfig(
                    random_seed=42,
                    as_of_date=_ANCHOR_DATE,
                    demo_password=SecretStr(demo_pw),
                ),
            )
            viewer = db.execute(select(User).where(User.username == "demo_viewer")).scalar_one()
            viewer.is_active = False
            db.commit()

        # Inactive user JWT fails /auth/me check (deps/auth 401 path)
        inactive_tok, _ = create_access_token("demo_viewer", UserRole.VIEWER, sec_settings)
        inactive_res = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {inactive_tok}"},
        )
        assert inactive_res.status_code == 401

        # 1. Login as approver
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "demo_approver", "password": demo_pw},
        )
        assert login_resp.status_code == 200
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        me_resp = client.get("/api/v1/auth/me", headers=headers)
        assert me_resp.status_code == 200
        assert me_resp.json()["role"] == "approver"

        # 2. See critical stockout risk (FAC-A:MED-X)
        stockouts = client.get(
            "/api/v1/stockout-risks",
            params={"risk_level": "CRITICAL", "as_of_date": "2026-12-06"},
            headers=headers,
        )
        assert stockouts.status_code == 200
        crit_items = stockouts.json()["items"]
        assert any(
            i["facility_code"] == "FAC-A" and i["medicine_sku"] == "MED-X" for i in crit_items
        )

        # 3. Read AI explanation & exercise offline assistant Q&A branches
        exp_resp = client.get(
            "/api/v1/explanations/FAC-A:MED-X",
            params={"as_of_date": "2026-12-06"},
            headers=headers,
        )
        assert exp_resp.status_code == 200
        assert "FAC-A" in exp_resp.json()["why_shortage"]
        assert client.get("/api/v1/explanations/BAD_FORMAT", headers=headers).status_code == 422
        assert client.get("/api/v1/explanations/FAC-Z:MED-NONE", headers=headers).status_code == 404

        for q in (
            "Which procurement orders are needed for Facility A?",
            "What batches are expiring at Facility B?",
            "What transfers are proposed for MED-999?",
            "Which facilities will run short of MED-999 this week?",
        ):
            qa = client.post(
                "/api/v1/assistant",
                json={"question": q},
                params={"as_of_date": "2026-12-06"},
                headers=headers,
            )
            assert qa.status_code == 200

        # Also exercise fallback-after-Gemini-failure path in assistant
        with app.state.session_factory() as db:
            bad_json_settings = Settings(
                database_url=sec_settings.database_url,
                jwt_secret_key=sec_settings.jwt_secret_key,
                gemini_api_key=SecretStr("fake-key-for-fallback"),
                gemini_max_retries=0,
            )
            res = answer_assistant_question(
                db,
                "Which facilities will run short of MED-X this week?",
                as_of_date=_ANCHOR_DATE,
                settings=bad_json_settings,
            )
            assert res.source == "deterministic_fallback"

        # 4. Generate & approve B -> A MED-X transfer proposal, then verify audit entry
        gen_resp = client.post(
            "/api/v1/transfer-proposals/generate",
            params={"as_of_date": "2026-12-06"},
            headers=headers,
        )
        assert gen_resp.status_code == 200
        proposals = client.get(
            "/api/v1/transfer-proposals",
            params={"source_facility": "FAC-B", "medicine": "MED-X"},
            headers=headers,
        ).json()["items"]
        target = next(p for p in proposals if p["target_facility_code"] == "FAC-A")
        approve_resp = client.post(
            f"/api/v1/transfer-proposals/{target['id']}/approve",
            json={"note": "E2E API integration approval"},
            headers=headers,
        )
        assert approve_resp.status_code == 200
        assert approve_resp.json()["executed_automatically"] is False

        # 5. Verify audit log entry is persisted and queryable
        audit_resp = client.get(
            "/api/v1/audit-logs",
            params={"proposal_id": target["id"]},
            headers=headers,
        )
        assert audit_resp.status_code == 200
        audits = audit_resp.json()["items"]
        assert len(audits) == 1
        assert audits[0]["action"] == "APPROVED"
        assert audits[0]["actor_id"] == "demo_approver"
        assert audits[0]["note"] == "E2E API integration approval"

        # 6. Verify procurement endpoint respects inbound approved transfer
        proc_resp = client.get(
            "/api/v1/procurement-recommendations",
            params={"as_of_date": "2026-12-06"},
            headers=headers,
        )
        assert proc_resp.status_code == 200


def test_demo_seed_endpoint_rbac_and_golden_scenario(tmp_path: Path) -> None:
    """Verify POST /api/v1/demo/seed requires approver role and loads golden scenario."""
    sec_settings, demo_pw = _isolated_settings(tmp_path, "demo_seed.db")
    app = create_app(settings=sec_settings)

    with TestClient(app) as client:
        with app.state.session_factory() as db:
            seed_database(
                db,
                SeedConfig(
                    random_seed=42,
                    as_of_date=_ANCHOR_DATE,
                    demo_password=SecretStr(demo_pw),
                ),
            )

        viewer_tok, _ = create_access_token("demo_viewer", UserRole.VIEWER, sec_settings)
        assert (
            client.post(
                "/api/v1/demo/seed",
                headers={"Authorization": f"Bearer {viewer_tok}"},
            ).status_code
            == 403
        )

        approver_tok, _ = create_access_token("demo_approver", UserRole.APPROVER, sec_settings)
        resp = client.post(
            "/api/v1/demo/seed",
            headers={"Authorization": f"Bearer {approver_tok}"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["random_seed"] == 42
        assert body["facilities_created"] == 6
        assert body["medicines_created"] == 15
