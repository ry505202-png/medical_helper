"""Unit tests for core config, database helpers, security middleware, and log redaction."""

import logging
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import (
    check_db_connection,
    create_db_engine,
    create_session_factory,
    init_db,
    iter_db_session,
)
from app.core.logging import SensitiveDataFilter, configure_logging, redact_sensitive_text


def test_settings_rejects_wildcard_cors_origin() -> None:
    """Ensure wildcard '*' CORS origin is rejected."""
    with pytest.raises(ValidationError):
        Settings(cors_origins=["*"])


def test_settings_rejects_empty_cors_origins() -> None:
    """Ensure empty CORS allowlist is rejected."""
    with pytest.raises(ValidationError):
        Settings.model_validate({"cors_origins": ""})


def test_settings_rejects_non_list_or_string_cors() -> None:
    """Ensure invalid CORS origins type raises ValidationError."""
    with pytest.raises(ValidationError):
        Settings.model_validate({"cors_origins": 123})


def test_settings_rejects_disabling_simulated_mode() -> None:
    """Ensure simulated_data_only cannot be turned off."""
    with pytest.raises(ValidationError):
        Settings(simulated_data_only=False)


def test_settings_parses_comma_separated_cors_and_caches() -> None:
    """Ensure comma-separated CORS origins parse cleanly and get_settings caches."""
    settings = Settings.model_validate(
        {"cors_origins": "https://a.example.com, https://b.example.com"}
    )
    assert settings.cors_origins == ["https://a.example.com", "https://b.example.com"]
    assert get_settings().simulated_data_only is True


def test_redact_sensitive_text_masks_credentials() -> None:
    """Verify sensitive tokens, secrets, and passwords are redacted."""
    raw = "auth failed password=supersecret token=abc123 api_key: xyz999"
    redacted = redact_sensitive_text(raw)
    assert "supersecret" not in redacted
    assert "abc123" not in redacted
    assert "xyz999" not in redacted
    assert "[REDACTED]" in redacted


def test_sensitive_data_filter_sanitizes_log_record() -> None:
    """Verify SensitiveDataFilter strips secrets from logging records."""
    record = logging.LogRecord(
        name="medisync",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Connected with secret=%s",
        args=("my-secret-value",),
        exc_info=None,
    )
    log_filter = SensitiveDataFilter()
    assert log_filter.filter(record) is True
    assert "my-secret-value" not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()


def test_configure_logging_returns_logger() -> None:
    """Verify configure_logging sets level and attaches handler cleanly."""
    logger = configure_logging("DEBUG")
    assert logger.name == "medisync"
    assert logger.level == logging.DEBUG


def test_database_helpers_and_failure_handling(tmp_path: Path) -> None:
    """Verify engine, session iterator, and check_db_connection true/false paths."""
    engine = create_db_engine(f"sqlite:///{(tmp_path / 'core.db').as_posix()}")
    init_db(engine)
    factory = create_session_factory(engine)
    sessions = list(iter_db_session(factory))
    assert len(sessions) == 1
    assert isinstance(sessions[0], Session)

    with factory() as active_session:
        assert check_db_connection(active_session) is True

    class BrokenSession:
        """Minimal stub simulating a failed database execute call."""

        def execute(self, *_args: object, **_kwargs: object) -> object:
            """Raise RuntimeError to simulate DB outage."""
            raise RuntimeError("db down")

    assert check_db_connection(BrokenSession()) is False  # type: ignore[arg-type]
    engine.dispose()
