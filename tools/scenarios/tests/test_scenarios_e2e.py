"""The demo scenarios as end-to-end tests, for `pytest -m e2e`.

They need the whole local system running (pwsh scripts/start-all.ps1).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from scenarios.scenarios import SCENARIOS
from scenarios.system import System

pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def system() -> Iterator[System]:
    running = System(log=lambda _: None)
    running.require_running()
    running.settle()
    yield running
    running.close()


@pytest.mark.parametrize("name", list(SCENARIOS))
def test_scenario(system: System, name: str) -> None:
    SCENARIOS[name](system)
