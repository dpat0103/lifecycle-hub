"""Idempotency keys (ADR 0007)."""

from __future__ import annotations

import pytest

from core.idempotency import idempotency_key
from core.model import EventType


def test_key_combines_worker_event_type_and_version() -> None:
    assert idempotency_key("W000123", EventType.MOVER, 4) == "W000123:mover:v4"


def test_same_change_gives_same_key() -> None:
    first = idempotency_key("W1", EventType.LEAVER, 7)
    second = idempotency_key("W1", EventType.LEAVER, 7)
    assert first == second


def test_different_version_or_type_gives_different_key() -> None:
    keys = {
        idempotency_key("W1", EventType.MOVER, 2),
        idempotency_key("W1", EventType.MOVER, 3),
        idempotency_key("W1", EventType.LEAVER, 3),
    }
    assert len(keys) == 3


@pytest.mark.parametrize(("worker_id", "version"), [("", 1), ("  ", 1), ("W1", 0), ("W1", -2)])
def test_invalid_input_is_rejected(worker_id: str, version: int) -> None:
    with pytest.raises(ValueError):
        idempotency_key(worker_id, EventType.JOINER, version)
