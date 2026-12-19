"""Structured JSON logging with correlation IDs and sensitive-data redaction."""

from __future__ import annotations

import logging
import re
import sys
from contextvars import ContextVar
from typing import Any

import structlog

REDACTED = "[REDACTED]"

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)
correlation_id_ctx: ContextVar[str | None] = ContextVar("correlation_id", default=None)

_SENSITIVE_KEY_SUBSTRINGS = (
    "password",
    "secret",
    "token",
    "authorization",
    "cookie",
    "api_key",
    "apikey",
    "jwt",
    "credential",
    "private_key",
    "dsn",
    "database_url",
    "redis_url",
    "email",
    "phone",
    "ssn",
)

_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*")
_URL_CREDS_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://)([^:@/\s]*):([^@/\s]+)@")


def _is_sensitive_key(key: str) -> bool:
    lowered = key.strip().lower()
    return any(part in lowered for part in _SENSITIVE_KEY_SUBSTRINGS)


def scrub_sensitive_string(value: str) -> str:
    """Redact inline Bearer tokens and URL passwords from log strings."""
    scrubbed = _BEARER_RE.sub(rf"\1{REDACTED}", value)
    return _URL_CREDS_RE.sub(rf"\1\2:{REDACTED}@", scrubbed)


def redact_value(value: Any, *, key: str | None = None) -> Any:
    """Recursively redact sensitive keys, inline tokens, and URL credentials."""
    if key is not None and _is_sensitive_key(key):
        return REDACTED
    if isinstance(value, dict):
        return {k: redact_value(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(item) for item in value]
    if isinstance(value, str):
        return scrub_sensitive_string(value)
    return value


def add_correlation_context(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Attach request_id and correlation_id from ContextVars when present."""
    req_id = request_id_ctx.get()
    corr_id = correlation_id_ctx.get()
    if req_id is not None and "request_id" not in event_dict:
        event_dict["request_id"] = req_id
    if corr_id is not None and "correlation_id" not in event_dict:
        event_dict["correlation_id"] = corr_id
    return event_dict


def redact_sensitive_processor(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Structlog processor that redacts secrets and PII before serialization."""
    return {k: redact_value(v, key=str(k)) for k, v in event_dict.items()}


def configure_logging(*, app_env: str = "development", log_level: str = "INFO") -> None:
    """Configure structlog and stdlib logging to emit structured JSON logs."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        add_correlation_context,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        redact_sensitive_processor,
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(),
        ],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level)

    if app_env == "production":
        logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
