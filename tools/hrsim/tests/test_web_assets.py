"""The three local pages share one stylesheet and one helper script.

Each page is served by a different program (the HR simulator, the hub and the
Downstream App), so each has its own copy. This keeps the copies identical.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
_COPIES = (
    _ROOT / "tools" / "hrsim" / "web",
    _ROOT / "hub" / "console",
    _ROOT / "app" / "wwwroot" / "admin",
)


@pytest.mark.parametrize("name", ["lifecycle.css", "lifecycle.js"])
def test_shared_assets_are_identical(name: str) -> None:
    contents = {
        folder.relative_to(_ROOT).as_posix(): (folder / name).read_bytes() for folder in _COPIES
    }
    reference = contents["tools/hrsim/web"]
    different = [folder for folder, content in contents.items() if content != reference]
    assert not different, f"{name} differs from tools/hrsim/web/{name} in: {', '.join(different)}"
