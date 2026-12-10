"""Idempotency keys for lifecycle events (ADR 0007).

Two events are the same event when they concern the same worker, are the same
kind of change and come from the same HR version. The key is stored with a
unique constraint, so recording the same change twice is impossible.
"""

from __future__ import annotations

from core.model import EventType


def idempotency_key(hr_worker_id: str, event_type: EventType, hr_version: int) -> str:
    """Build the idempotency key for one lifecycle event.

    Args:
        hr_worker_id: The worker's HR key.
        event_type: The kind of lifecycle change.
        hr_version: The HR version of the worker record the change was seen in.

    Returns:
        A readable key such as ``W000123:mover:v4``.

    Raises:
        ValueError: If the worker ID is blank or the version is not positive.
    """
    if not hr_worker_id.strip():
        raise ValueError("hr_worker_id must not be blank")
    if hr_version < 1:
        raise ValueError("hr_version must be positive")
    return f"{hr_worker_id}:{event_type.value}:v{hr_version}"
