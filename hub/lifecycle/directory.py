"""The directory, behind an interface (AGENTS.md Section 14).

Locally the directory is a JSON file kept by the simulated HR process; in Azure
it would be Microsoft Graph, which is not built. The hub only reads it until AGENTS.md
Section 9 item 8 is decided.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from core.reconciliation import DirectoryAccount


class Directory(Protocol):
    """Read access to directory user accounts."""

    def list_accounts(self) -> list[DirectoryAccount]:
        """Every user account in the directory."""

    def find_by_upn(self, user_principal_name: str) -> DirectoryAccount | None:
        """One account by user principal name, or None."""


class FakeDirectory:
    """A directory backed by the synthetic JSON file at FAKE_DIRECTORY_PATH."""

    def __init__(self, path: Path) -> None:
        """Read accounts from the file at ``path``; a missing file is an empty directory."""
        self._path = path

    def list_accounts(self) -> list[DirectoryAccount]:
        """Every account in the file."""
        if not self._path.exists():
            return []
        data = json.loads(self._path.read_text(encoding="utf-8"))
        return [
            DirectoryAccount(
                object_id=str(user["object_id"]),
                user_principal_name=str(user["user_principal_name"]).lower(),
                enabled=bool(user["account_enabled"]),
            )
            for user in data.get("users", [])
        ]

    def find_by_upn(self, user_principal_name: str) -> DirectoryAccount | None:
        """One account by user principal name, case-insensitively."""
        wanted = user_principal_name.lower()
        return next((a for a in self.list_accounts() if a.user_principal_name == wanted), None)
