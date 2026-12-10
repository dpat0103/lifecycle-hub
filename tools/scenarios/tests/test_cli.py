"""The scenario runner's command line, without a running system."""

from __future__ import annotations

import pytest

from scenarios.__main__ import main
from scenarios.scenarios import SCENARIOS


def test_scenarios_cover_the_demo_list() -> None:
    assert list(SCENARIOS) == [
        "joiner", "mover", "leaver", "app-down", "duplicate", "bad-row", "drift", "orphan", "audit",
    ]  # fmt: skip
    assert all(s.__doc__ for s in SCENARIOS.values())


def test_unknown_scenario_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["no-such-scenario"])
    assert exit_info.value.code == 2
    assert "unknown scenario no-such-scenario" in capsys.readouterr().err


def test_stopped_system_fails_fast(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("HRSIM_BASE_URL", "HUB_BASE_URL", "APP_BASE_URL"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    assert main(["joiner"]) == 2
    assert "start-all.ps1" in capsys.readouterr().out
