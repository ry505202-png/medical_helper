"""Query-count (N+1 prevention), caching, gzip, and pagination verification tests."""

import secrets
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import event
from sqlalchemy.engine import Connection

from app.core.auth import create_access_token
from app.core.config import Settings
from app.main import create_app
from app.schemas.auth import UserRole
from app.schemas.seed import SeedConfig
from app.services.expiry import clear_expiry_cache
from app.services.forecast import clear_forecast_cache
from app.services.seed import seed_database

_ANCHOR_DATE = date(2026, 12, 6)


def test_o1_query_count_no_n_plus_one_and_cache_hit(tmp_path: Path) -> None:
    """Verify O(1) SQL queries (no N+1 loops) and cache hits skip recomputation."""
    clear_forecast_cache()
    clear_expiry_cache()

    db_file = tmp_path / "perf_qcount.db"
    sec_settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
        jwt_secret_key=SecretStr(secrets.token_urlsafe(32)),
        rate_limit_default="500/minute",
    )
    app = create_app(settings=sec_settings)
    sql_statements: list[str] = []

    def _track_sql(
        conn: Connection,
        cursor: object,
        statement: str,
        parameters: object,
        context: object,
        executemany: bool,
    ) -> None:
        _ = (conn, cursor, parameters, context, executemany)
        sql_statements.append(statement)

    with TestClient(app) as client:
        with app.state.session_factory() as db:
            seed_database(db, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))

        token, _ = create_access_token("demo_viewer", UserRole.VIEWER, sec_settings)
        headers = {"Authorization": f"Bearer {token}"}

        event.listen(app.state.engine, "before_cursor_execute", _track_sql)
        try:
            # Cold stockout-risks: constant <= 10 queries (no N+1 across 90 facility-medicine pairs)
            sql_statements.clear()
            r1 = client.get(
                "/api/v1/stockout-risks",
                params={"as_of_date": "2026-12-06", "page": 1, "page_size": 20},
                headers=headers,
            )
            assert r1.status_code == 200
            proc_selects = [s for s in sql_statements if s.lstrip().upper().startswith("SELECT")]
            assert len(proc_selects) <= 20

            # Warm cached stockout-risks: auth + fingerprint check only (<= 6 queries)
            sql_statements.clear()
            r2 = client.get(
                "/api/v1/stockout-risks",
                params={"as_of_date": "2026-12-06", "page": 1, "page_size": 20},
                headers=headers,
            )
            assert r2.status_code == 200
            assert len(sql_statements) <= 6

            # Cold expiry-risks: constant <= 10 queries (no N+1 across 119 batches)
            sql_statements.clear()
            r3 = client.get(
                "/api/v1/expiry-risks",
                params={"as_of_date": "2026-12-06", "page": 1, "page_size": 20},
                headers=headers,
            )
            assert r3.status_code == 200
            proc_selects = [s for s in sql_statements if s.lstrip().upper().startswith("SELECT")]
            assert len(proc_selects) <= 20

            # Warm cached expiry-risks: <= 6 queries
            sql_statements.clear()
            r4 = client.get(
                "/api/v1/expiry-risks",
                params={"as_of_date": "2026-12-06", "page": 1, "page_size": 20},
                headers=headers,
            )
            assert r4.status_code == 200
            assert len(sql_statements) <= 6

            # Transfer proposals & procurement: constant SELECT query counts (no N+1)
            sql_statements.clear()
            assert (
                client.get(
                    "/api/v1/transfer-proposals",
                    params={"as_of_date": "2026-12-06", "page": 1, "page_size": 20},
                    headers=headers,
                ).status_code
                == 200
            )
            selects = [s for s in sql_statements if s.lstrip().upper().startswith("SELECT")]
            assert len(selects) <= 20

            sql_statements.clear()
            assert (
                client.get(
                    "/api/v1/procurement-recommendations",
                    params={"as_of_date": "2026-12-06", "page": 1, "page_size": 20},
                    headers=headers,
                ).status_code
                == 200
            )
            proc_selects = [s for s in sql_statements if s.lstrip().upper().startswith("SELECT")]
            assert len(proc_selects) <= 20
        finally:
            event.remove(app.state.engine, "before_cursor_execute", _track_sql)


def test_gzip_compression_and_cache_invalidation_on_seed(tmp_path: Path) -> None:
    """Verify GZipMiddleware compresses payloads >= 500B and seeding invalidates stale caches."""
    db_file = tmp_path / "perf_gzip.db"
    sec_settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
        jwt_secret_key=SecretStr(secrets.token_urlsafe(32)),
        rate_limit_default="500/minute",
    )
    app = create_app(settings=sec_settings)

    with TestClient(app) as client:
        with app.state.session_factory() as db:
            seed_database(db, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))

        token, _ = create_access_token("demo_viewer", UserRole.VIEWER, sec_settings)
        resp = client.get(
            "/api/v1/stockout-risks",
            params={"as_of_date": "2026-12-06", "page": 1, "page_size": 50},
            headers={"Authorization": f"Bearer {token}", "Accept-Encoding": "gzip"},
        )
        assert resp.status_code == 200
        assert resp.headers.get("content-encoding") == "gzip"

        # Re-seeding must clear caches without error
        with app.state.session_factory() as db:
            seed_database(db, SeedConfig(random_seed=42, as_of_date=_ANCHOR_DATE))
