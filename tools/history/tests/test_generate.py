"""The simulated history is repeatable, consistent and contains its planted patterns."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from statistics import mean

import pytest

from core.roles import RoleMappingRule
from history.generate import DRIFTING_DEPARTMENT, Finding, History, HistoryOptions, generate_history

APP = 1
END = date(2026, 12, 24)
RULES = [
    RoleMappingRule(APP, "app.user"),
    RoleMappingRule(APP, "deploy.engineer", department="ENG"),
    RoleMappingRule(APP, "tickets.agent", department="SUP"),
    RoleMappingRule(APP, "crm.user", department="SAL"),
    RoleMappingRule(APP, "crm.user", department="MKT"),
    RoleMappingRule(APP, "reports.viewer", department="FIN"),
]


@pytest.fixture(scope="module")
def history() -> History:
    return generate_history(HistoryOptions(end=END), RULES, APP)


# The end date moves every day by default, so the story has to survive any of them.
@pytest.fixture(
    scope="module",
    params=[END, date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 13), date(2027, 6, 30)],
    ids=str,
)
def any_history(request: pytest.FixtureRequest) -> History:
    return generate_history(HistoryOptions(end=request.param), RULES, APP)


def test_same_options_give_the_same_history(history: History) -> None:
    assert generate_history(HistoryOptions(end=END), RULES, APP) == history


def test_another_seed_gives_another_history(history: History) -> None:
    assert generate_history(HistoryOptions(end=END, seed=7), RULES, APP) != history


def test_nothing_happens_outside_the_period(history: History) -> None:
    as_of = history.runs[-1].finished_at
    first = datetime(2025, 12, 24, tzinfo=UTC)
    moments = [e.detected_at for e in history.events]
    moments += [o.created_at for o in history.operations]
    moments += [o.completed_at for o in history.operations]
    moments += [f.detected_at for f in history.findings]
    moments += [f.resolved_at for f in history.findings if f.resolved_at]

    assert as_of.date() == END
    assert all(first <= moment <= as_of for moment in moments)


def test_findings_never_resolve_before_they_are_detected(history: History) -> None:
    for finding in history.findings:
        assert (finding.resolution == "open") == (finding.resolved_at is None)
        if finding.resolved_at:
            assert finding.resolved_at >= finding.detected_at


def test_one_subject_never_has_two_findings_at_once(history: History) -> None:
    by_subject: dict[str, list[Finding]] = {}
    for finding in history.findings:
        by_subject.setdefault(finding.subject_key, []).append(finding)

    for findings in by_subject.values():
        for earlier, later in zip(findings, findings[1:], strict=False):
            assert earlier.last_seen_run_id < later.run_id


def test_every_failed_leaver_was_found_still_active(history: History) -> None:
    failed = {o.event_id for o in history.operations if o.event_id and o.status != "succeeded"}
    leavers = {
        e.person_id
        for e in history.events
        if e.event_id in failed and e.event_type.value == "leaver"
    }
    found = {f.person_id for f in history.findings if f.finding_type == "leaver_active"}

    assert leavers
    assert leavers == found


def test_policy_decides_which_findings_are_fixed_automatically(history: History) -> None:
    automatic = {f.finding_type for f in history.findings if f.resolution == "auto_remediated"}

    assert automatic == {"role_drift", "leaver_active"}


def test_events_have_unique_keys_and_rising_versions(history: History) -> None:
    keys = [e.idempotency_key for e in history.events]
    assert len(set(keys)) == len(keys)

    versions: dict[int, int] = {}
    for event in history.events:
        assert event.version > versions.get(event.person_id, 0)
        versions[event.person_id] = event.version


def test_runs_count_every_difference_they_saw(history: History) -> None:
    last = history.runs[-1]
    unresolved = Counter(
        f.finding_type for f in history.findings if f.resolution in ("open", "accepted")
    )
    fixed_in_last_run = Counter(
        f.finding_type
        for f in history.findings
        if f.last_seen_run_id == last.run_id and f.resolution == "auto_remediated"
    )

    assert unresolved
    assert Counter(last.counts) == unresolved + fixed_in_last_run


def test_planted_outage_month_stands_out(any_history: History) -> None:
    # Every failure counts, as in the report's chart, not only failed HR changes.
    failed = Counter(
        o.created_at.strftime("%Y-%m") for o in any_history.operations if o.status != "succeeded"
    )
    (_, count), (_, runner_up) = failed.most_common(2)

    assert count >= 2 * runner_up


def test_planted_department_drifts_most(any_history: History) -> None:
    departments = {p.person_id: p.department for p in any_history.people}
    drift = Counter(
        departments[f.person_id]
        for f in any_history.findings
        if f.finding_type == "role_drift" and f.person_id
    )
    (department, count), (_, runner_up) = drift.most_common(2)

    assert department == DRIFTING_DEPARTMENT
    assert count >= 2 * runner_up


def test_orphans_are_closed_faster_over_the_year(any_history: History) -> None:
    days = [
        (f.resolved_at - f.detected_at) / timedelta(days=1)
        for f in any_history.findings
        if f.finding_type == "orphan_account"
        and f.resolution == "manually_resolved"
        and f.resolved_at
    ]
    half = len(days) // 2

    assert mean(days[:half]) > 1.5 * mean(days[half:])


def test_some_findings_are_still_open_at_the_end(any_history: History) -> None:
    still_open = [f for f in any_history.findings if f.resolution == "open"]
    ages = [(any_history.runs[-1].finished_at - f.detected_at).days for f in still_open]

    assert 5 <= len(still_open) <= 25
    assert sum(age > 30 for age in ages) >= 3


def test_a_period_too_short_for_the_patterns_is_refused() -> None:
    with pytest.raises(ValueError, match="at least 180"):
        generate_history(HistoryOptions(end=END, days=60), RULES, APP)


def test_too_few_people_are_refused() -> None:
    with pytest.raises(ValueError, match="at least 50"):
        generate_history(HistoryOptions(end=END, people=10), RULES, APP)


def test_operations_are_numbered_in_time_order(history: History) -> None:
    assert [o.operation_id for o in history.operations] == list(
        range(1, len(history.operations) + 1)
    )
    created = [o.created_at for o in history.operations]
    assert created == sorted(created)


def test_a_failed_run_is_never_the_last_to_see_a_finding(history: History) -> None:
    succeeded = {r.run_id for r in history.runs if r.status == "succeeded"}
    assert all(f.last_seen_run_id in succeeded for f in history.findings)
