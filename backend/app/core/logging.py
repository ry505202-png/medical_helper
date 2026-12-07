"""Structured logging utilities with sensitive-data redaction."""

import logging
import re

_SENSITIVE_PATTERN = re.compile(
    r"(?i)(password|passwd|secret|token|api[_-]?key|authorization|bearer)\s*[:=]\s*[^\s,;]+",
)


def redact_sensitive_text(message: str) -> str:
    """Mask credential-like key/value substrings from log messages.

    Args:
        message: Raw formatted log text.

    Returns:
        Sanitized log text with sensitive values replaced by '[REDACTED]'.
    """
    return _SENSITIVE_PATTERN.sub(r"\1=[REDACTED]", message)


class SensitiveDataFilter(logging.Filter):
    """Logging filter that strips potential credentials or secrets from records."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Redact sensitive patterns from the log message and arguments.

        Args:
            record: LogRecord about to be emitted.

        Returns:
            Always True so the sanitized record is emitted.
        """
        rendered = record.getMessage()
        sanitized = redact_sensitive_text(rendered)
        record.msg = sanitized
        record.args = ()
        return True


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Configure root application logger with sensitive-data redaction.

    Args:
        level: Logging level name (e.g., 'INFO', 'DEBUG').

    Returns:
        Configured 'medisync' logger instance.
    """
    logger = logging.getLogger("medisync")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        handler.setFormatter(formatter)
        handler.addFilter(SensitiveDataFilter())
        logger.addHandler(handler)
    return logger
