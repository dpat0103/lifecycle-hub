"""Hub settings, read once from the environment.

Locally the values come from .env through scripts/modules/LocalStack.psm1; in
Azure they would come from app settings and managed identity, which is not built. Switching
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
    # Pauses between SCIM attempts within one delivery. Service Bus redelivers a
    # failed message straight away, so with 10 deliveries an app that refuses
    # connections is retried for about 10 x 15 s = 2.5 minutes before the message
    # is dead-lettered; an app that hangs until the 10 s timeout, for about 10 x
    # (5 x 10 s + 15 s) = 11 minutes. Once the app is back, a dead-lettered event
    # is resent with POST /api/events/{id}/redeliver?retry_failed=true. Each
    # delivery stays well inside the 5-minute lock renewal in host.json for a
    # handful of apps.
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
