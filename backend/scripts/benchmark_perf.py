"""Benchmark MediSync key endpoints at 50 facilities x 200 medicines x 2 years (7.3M rows)."""

import json
import secrets
import sqlite3
import tempfile
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.auth import create_access_token, hash_password
from app.core.config import Settings
from app.core.database import create_db_engine, init_db
from app.main import create_app
from app.schemas.auth import UserRole
from app.services.expiry import clear_expiry_cache
from app.services.forecast import clear_forecast_cache

_ANCHOR = date(2026, 12, 7)
_N_FAC = 50
_N_MED = 200
_N_DAYS = 730


def _populate_large_db(db_path: Path) -> None:
    """Populate 50 facilities x 200 medicines x 730 days via fast sqlite3 bulk inserts."""
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    init_db(engine)
    engine.dispose()

    now_iso = datetime.now(UTC).isoformat()
    pw_hash = hash_password("BenchPass!2026")
    rng = np.random.default_rng(42)

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA synchronous = OFF;")
        conn.execute("PRAGMA journal_mode = OFF;")
        conn.execute("PRAGMA cache_size = -128000;")
        conn.execute("PRAGMA temp_store = MEMORY;")

        fac_rows = [
            (
                i,
                f"FAC-{i:03d}",
                f"Facility {i:03d}",
                ("HOSPITAL", "CLINIC", "PHC")[i % 3],
                f"Region-{(i % 5) + 1}",
                12.9 + (i * 0.05),
                77.5 + (i * 0.05),
                2 + (i % 4),
                1,
                now_iso,
            )
            for i in range(1, _N_FAC + 1)
        ]
        conn.executemany(
            "INSERT INTO facilities (id, code, name, facility_type, region, latitude, longitude, "
            "lead_time_days, is_active, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            fac_rows,
        )

        dist_rows = [
            (i, j, float(abs(i - j) * 12.5), float(abs(i - j) * 0.4))
            for i in range(1, _N_FAC + 1)
            for j in range(1, _N_FAC + 1)
            if i != j
        ]
        conn.executemany(
            "INSERT INTO facility_distances (from_facility_id, to_facility_id, distance_km, "
            "transit_hours) VALUES (?, ?, ?, ?)",
            dist_rows,
        )

        med_rows = [
            (
                m,
                f"MED-{m:03d}",
                f"Essential Medicine {m:03d}",
                ("Antibiotics", "Analgesics", "Cardiovascular", "Endocrine")[m % 4],
                "unit",
                round(1.5 + (m % 20) * 0.75, 2),
                1.0 + (m % 5),
                365,
                30,
                3 + (m % 7),
                now_iso,
            )
            for m in range(1, _N_MED + 1)
        ]
        conn.executemany(
            "INSERT INTO medicines (id, sku, name, category, unit, unit_cost, "
            "criticality_weight, shelf_life_days, min_shelf_life_days, lead_time_days, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            med_rows,
        )

        conn.execute(
            "INSERT INTO users (username, full_name, role, password_hash, is_active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("demo_approver", "Bench Approver", "approver", pw_hash, 1, now_iso),
        )

        # 10,000 pairs x 1-2 batches = 15,000 batches
        batch_rows: list[tuple[object, ...]] = []
        recv_iso = (_ANCHOR - timedelta(days=90)).isoformat()
        for f_id in range(1, _N_FAC + 1):
            for m_id in range(1, _N_MED + 1):
                exp_days = 15 if (f_id + m_id) % 7 == 0 else 120
                qty = int(rng.integers(5, 180))
                batch_rows.append(
                    (
                        f_id,
                        m_id,
                        f"B-{f_id:03d}-{m_id:03d}-1",
                        qty,
                        (_ANCHOR + timedelta(days=exp_days)).isoformat(),
                        recv_iso,
                        now_iso,
                    )
                )
                if (f_id + m_id) % 2 == 0:
                    batch_rows.append(
                        (
                            f_id,
                            m_id,
                            f"B-{f_id:03d}-{m_id:03d}-2",
                            int(rng.integers(20, 120)),
                            (_ANCHOR + timedelta(days=240)).isoformat(),
                            recv_iso,
                            now_iso,
                        )
                    )
        conn.executemany(
            "INSERT INTO inventory_batches (facility_id, medicine_id, batch_number, "
            "quantity_on_hand, expiry_date, received_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            batch_rows,
        )

        # 50 * 200 * 730 = 7,300,000 consumption rows inserted in chunks
        date_strs = [
            (_ANCHOR - timedelta(days=_N_DAYS - 1 - d)).isoformat() for d in range(_N_DAYS)
        ]
        for f_id in range(1, _N_FAC + 1):
            chunk: list[tuple[object, ...]] = []
            qtys = rng.integers(1, 15, size=(_N_MED, _N_DAYS))
            for m_idx in range(_N_MED):
                m_id = m_idx + 1
                row_qtys = qtys[m_idx]
                for d_idx in range(_N_DAYS):
                    chunk.append((f_id, m_id, date_strs[d_idx], int(row_qtys[d_idx]), now_iso))
            conn.executemany(
                "INSERT INTO consumption_history (facility_id, medicine_id, usage_date, "
                "quantity_consumed, created_at) VALUES (?, ?, ?, ?, ?)",
                chunk,
            )

        conn.commit()
    finally:
        conn.close()


def main() -> None:
    """Run cold + warm p50/p95 benchmarks and print JSON metrics."""
    temp_dir = Path(tempfile.mkdtemp(prefix="medisync_bench_"))
    db_path = temp_dir / "bench.db"

    t_seed_start = time.perf_counter()
    _populate_large_db(db_path)
    seed_s = round(time.perf_counter() - t_seed_start, 2)
    print(f"Populated 7.3M rows in {seed_s}s", flush=True)

    clear_forecast_cache()
    clear_expiry_cache()

    settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        cors_origins=["http://localhost:5173"],
        jwt_secret_key=SecretStr(secrets.token_urlsafe(32)),
        rate_limit_default="5000/minute",
    )
    app = create_app(settings=settings)
    token, _ = create_access_token("demo_approver", UserRole.APPROVER, settings)
    headers = {"Authorization": f"Bearer {token}", "Accept-Encoding": "gzip"}
    params = {"as_of_date": _ANCHOR.isoformat(), "page": 1, "page_size": 20}

    endpoints = [
        "/api/v1/stockout-risks",
        "/api/v1/expiry-risks",
        "/api/v1/transfer-proposals",
        "/api/v1/procurement-recommendations",
        "/api/v1/audit-logs",
    ]

    results: dict[str, dict[str, object]] = {}
    with TestClient(app) as client:
        for ep in endpoints:
            print(f"Benchmarking {ep}...", flush=True)
            t0 = time.perf_counter()
            r_cold = client.get(ep, params=params, headers=headers)
            cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if r_cold.status_code != 200:
                raise RuntimeError(f"{ep} failed: {r_cold.status_code}")
            print(f"  cold={cold_ms}ms", flush=True)

            warm_samples: list[float] = []
            for _ in range(20):
                t1 = time.perf_counter()
                r_warm = client.get(ep, params=params, headers=headers)
                warm_samples.append((time.perf_counter() - t1) * 1000.0)
                if r_warm.status_code != 200:
                    raise RuntimeError(f"{ep} warm failed: {r_warm.status_code}")

            results[ep] = {
                "cold_ms": cold_ms,
                "warm_p50_ms": round(float(np.percentile(warm_samples, 50)), 2),
                "warm_p95_ms": round(float(np.percentile(warm_samples, 95)), 2),
                "gzip": r_cold.headers.get("content-encoding") == "gzip",
            }

    print(
        json.dumps(
            {
                "dataset": {
                    "facilities": _N_FAC,
                    "medicines": _N_MED,
                    "days": _N_DAYS,
                    "consumption_rows": _N_FAC * _N_MED * _N_DAYS,
                },
                "seed_seconds": seed_s,
                "endpoints": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
