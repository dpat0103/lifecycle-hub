"""The scenario runner's command line, without a running system."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from scenarios.__main__ import main
from scenarios.scenarios import SCENARIOS
from scenarios.system import ScenarioError, System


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


def _system(handler: Callable[[httpx.Request], httpx.Response]) -> System:
    system = System(hub_url="http://hub", log=lambda _: None)
    system._http = httpx.Client(transport=httpx.MockTransport(handler))
    return system


def test_writes_are_sent_as_json_even_when_empty() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"status": "unchanged"})

    _system(handler).ingest_now()
    assert seen[0].headers["Content-Type"] == "application/json"
    assert seen[0].content == b"{}"


def test_transport_errors_fail_the_scenario_not_the_run() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ScenarioError, match="ReadTimeout"):
        _system(handler).person("W000001")


def test_reconcile_waits_while_another_run_holds_the_lock() -> None:
    answers = iter([httpx.Response(409, json={}), httpx.Response(200, json={"run_id": 7})])
    system = _system(lambda request: next(answers))
    system_wait = system.wait_for

    def quick_wait(
        what: str, probe: Callable[[], object], timeout: float = 60, every: float = 1.5
    ) -> object:
        return system_wait(what, probe, timeout, every=0)

    system.wait_for = quick_wait  # type: ignore[method-assign,assignment]
    assert system.reconcile() == {"run_id": 7}
