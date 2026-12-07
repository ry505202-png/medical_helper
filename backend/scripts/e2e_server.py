"""Deterministic seeded uvicorn server helper for Playwright end-to-end tests."""

import os
import tempfile
from datetime import date
from pathlib import Path

import uvicorn
from pydantic import SecretStr

from app.core.config import Settings
from app.core.database import create_db_engine, create_session_factory, init_db
from app.main import create_app
from app.schemas.seed import SeedConfig
from app.services.seed import seed_database


def main() -> None:
    """Seed an isolated SQLite database and serve MediSync FastAPI on 127.0.0.1:8000."""
    temp_dir = Path(tempfile.mkdtemp(prefix="medisync_e2e_"))
    db_file = temp_dir / "e2e.db"
    demo_pw = os.environ.get("MEDISYNC_DEMO_PASSWORD", "E2eSimulatedPass!2026")
    jwt_secret = os.environ.get(
        "MEDISYNC_JWT_SECRET_KEY",
        "medisync-e2e-deterministic-jwt-signing-key-32chars",
    )

    e2e_settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://127.0.0.1:4173", "http://localhost:4173"],
        jwt_secret_key=SecretStr(jwt_secret),
        demo_password=SecretStr(demo_pw),
        rate_limit_default="500/minute",
    )

    engine = create_db_engine(e2e_settings.database_url)
    init_db(engine)
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as session:
            seed_database(
                session,
                SeedConfig(
                    random_seed=42,
                    as_of_date=date.today(),
                    demo_password=SecretStr(demo_pw),
                ),
            )
    finally:
        engine.dispose()

    app = create_app(settings=e2e_settings)
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")


if __name__ == "__main__":
    main()
