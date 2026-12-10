"""Logging with the correlation ID on every line.

Locally the Functions host prints these lines to the console; in Azure they go
to Application Insights (Phase 3). Either way, searching for one correlation ID
shows the whole journey of one HR change (AGENTS.md Section 8).
"""

from __future__ import annotations

import logging
from collections.abc import MutableMapping
from typing import Any


class CorrelatedLogger(logging.LoggerAdapter[logging.Logger]):
    """Prefixes each message with the correlation ID and adds it to ``extra``."""

    def process(
        self, msg: Any, kwargs: MutableMapping[str, Any]
    ) -> tuple[Any, MutableMapping[str, Any]]:
        """Add the correlation ID to the message and the structured fields."""
        correlation_id = (self.extra or {}).get("correlation_id", "-")
        kwargs.setdefault("extra", {})["correlation_id"] = correlation_id
        return f"[correlation_id={correlation_id}] {msg}", kwargs


def correlated(logger: logging.Logger, correlation_id: str | None) -> CorrelatedLogger:
    """A logger whose lines carry this correlation ID."""
    return CorrelatedLogger(logger, {"correlation_id": correlation_id or "-"})
