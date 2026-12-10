"""The fake directory file."""

from __future__ import annotations

import json
from pathlib import Path

from hrsim.directory import FakeDirectoryFile, object_id_for


def test_missing_file_is_an_empty_directory(tmp_path: Path) -> None:
    assert FakeDirectoryFile(tmp_path / "none.json").load() == {}


def test_upsert_enable_disable_and_remove(tmp_path: Path) -> None:
    directory = FakeDirectoryFile(tmp_path / "directory.json")
    directory.upsert("W000001", "Avery.Stone@example.test", "Avery Stone", enabled=True)

    user = directory.load()["avery.stone@example.test"]
    assert user.account_enabled
    assert user.object_id == object_id_for("W000001")

    assert directory.set_enabled("AVERY.STONE@example.test", False)
    assert not directory.load()["avery.stone@example.test"].account_enabled
    assert directory.remove("avery.stone@example.test")
    assert directory.load() == {}
    assert not directory.set_enabled("nobody@example.test", True)
    assert not directory.remove("nobody@example.test")


def test_file_shape_is_what_the_hub_reads(tmp_path: Path) -> None:
    path = tmp_path / "directory.json"
    FakeDirectoryFile(path).upsert("W1", "a@example.test", "A", enabled=False)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data == {
        "users": [
            {
                "object_id": object_id_for("W1"),
                "user_principal_name": "a@example.test",
                "display_name": "A",
                "account_enabled": False,
            }
        ]
    }


def test_object_ids_are_stable() -> None:
    assert object_id_for("W000001") == object_id_for("W000001")
    assert object_id_for("W000001") != object_id_for("W000002")
