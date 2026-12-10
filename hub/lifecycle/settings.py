"""Hub settings, read once from the environment.

Locally the values come from .env through scripts/modules/LocalStack.psm1; in
Azure they will come from app settings and managed identity (Phase 2). Switching
between the two is configuration only (AGENTS.md Section 14).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Everything the hub needs to reach its dependencies."""

    hub_sql_connection: str
    hr_sql_connection: str
    servicebus_connection: str
    lifecycle_topic: str
    scim_dev_token: str | None
    fake_directory_path: Path | None
    # Must match MaxDeliveryCount on the subscriptions (infra/local/servicebus-config.json).
    max_delivery_count: int = 10
    scim_timeout_seconds: float = 10.0
    # Pauses between SCIM attempts within one delivery. With 10 deliveries this
    # rides out an app outage of a few minutes before a message is dead-lettered.
    retry_delays_seconds: tuple[float, ...] = (1.0, 2.0, 4.0, 8.0)

    @classmethod
    def from_environment(cls) -> Settings:
        """Read settings from environment variables."""
        directory = os.environ.get("FAKE_DIRECTORY_PATH")
        delays = os.environ.get("SCIM_RETRY_DELAYS_SECONDS")
        return cls(
            hub_sql_connection=os.environ["HUB_SQL_CONNECTION"],
            hr_sql_connection=os.environ["HR_SQL_CONNECTION"],
            servicebus_connection=os.environ["SERVICEBUS_CONNECTION"],
            lifecycle_topic=os.environ.get("LIFECYCLE_TOPIC", "lifecycle-events"),
            scim_dev_token=os.environ.get("SCIM_DEV_TOKEN") or None,
            fake_directory_path=Path(directory) if directory else None,
            max_delivery_count=int(os.environ.get("SB_MAX_DELIVERY_COUNT", "10")),
            retry_delays_seconds=(
                tuple(float(d) for d in delays.split(",")) if delays else (1.0, 2.0, 4.0, 8.0)
            ),
        )
