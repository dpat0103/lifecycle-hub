"""The fake directory: a JSON file standing in for Microsoft Entra ID locally.

Entra ID cannot run locally (AGENTS.md Section 14), so this file plays the part
of the directory that IT maintains. The simulated HR process keeps it roughly in
step with HR (new hires get an enabled account, leavers are disabled), and the
mismatch commands break it on purpose so reconciliation has something to find.
The hub only ever reads it (AGENTS.md Section 9, item 8).
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

# A fixed namespace makes object IDs stable for the same worker across resets.
_OBJECT_ID_NAMESPACE = uuid.UUID("6f0c2a4e-6d0e-4f8a-9a52-2b8f3c1d7e10")


@dataclass
class DirectoryUser:
    """One directory account, in the shape the hub's fake directory reads."""

    object_id: str
    user_principal_name: str
    display_name: str
    account_enabled: bool


def object_id_for(worker_id: str) -> str:
    """A stable, synthetic object ID for a worker's directory account."""
    return str(uuid.uuid5(_OBJECT_ID_NAMESPACE, worker_id))


class FakeDirectoryFile:
    """Reads and writes the fake directory JSON file."""

    def __init__(self, path: Path) -> None:
        """Use the directory file at ``path``; it is created on first write."""
        self.path = path

    @classmethod
    def from_environment(cls) -> FakeDirectoryFile:
        """The file named by FAKE_DIRECTORY_PATH."""
        return cls(Path(os.environ["FAKE_DIRECTORY_PATH"]))

    def load(self) -> dict[str, DirectoryUser]:
        """All accounts keyed by lower-case user principal name."""
        if not self.path.exists():
            return {}
        data = json.loads(self.path.read_text(encoding="utf-8"))
        users = [DirectoryUser(**item) for item in data.get("users", [])]
        return {u.user_principal_name.lower(): u for u in users}

    def save(self, users: dict[str, DirectoryUser]) -> None:
        """Replace the file atomically, so a reader never sees half a file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ordered = sorted(users.values(), key=lambda u: u.user_principal_name)
        payload = json.dumps({"users": [asdict(u) for u in ordered]}, indent=2)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(payload + "\n", encoding="utf-8")
        os.replace(temporary, self.path)

    def upsert(self, worker_id: str, upn: str, display_name: str, enabled: bool) -> None:
        """Create or update the account for one worker."""
        users = self.load()
        users[upn.lower()] = DirectoryUser(
            object_id_for(worker_id), upn.lower(), display_name, enabled
        )
        self.save(users)

    def set_enabled(self, upn: str, enabled: bool) -> bool:
        """Enable or disable an account. Returns False when there is no such account."""
        users = self.load()
        user = users.get(upn.lower())
        if user is None:
            return False
        user.account_enabled = enabled
        self.save(users)
        return True

    def remove(self, upn: str) -> bool:
        """Delete an account. Returns False when there is no such account."""
        users = self.load()
        if users.pop(upn.lower(), None) is None:
            return False
        self.save(users)
        return True
