"""Pytest fixtures for isolated MediSync backend testing."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    """Create isolated test settings backed by a temporary SQLite database.

    Args:
        tmp_path: Pytest temporary directory fixture.

    Returns:
        Validated Settings instance for tests.
    """
    db_file = tmp_path / "test_medisync.db"
    return Settings(
        app_name="MediSync-Test",
        environment="test",
        simulated_data_only=True,
        database_url=f"sqlite:///{db_file.as_posix()}",
        cors_origins=["http://localhost:5173"],
        rate_limit_default="100/minute",
        cache_ttl_seconds=60,
        log_level="INFO",
    )


@pytest.fixture()
def client(test_settings: Settings) -> Generator[TestClient, None, None]:
    """Yield a FastAPI TestClient running with isolated lifespan and DB.

    Args:
        test_settings: Isolated test Settings fixture.

    Yields:
        Active FastAPI TestClient.
    """
    app = create_app(settings=test_settings)
    with TestClient(app) as test_client:
        yield test_client
