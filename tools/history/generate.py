"""Generate about a year of believable hub history, with no I/O.

A few days of local use give a report nothing to show, so this module invents a
year of it: HR changes, what the hub did about each one, and what reconciliation
found. Every person is synthetic. The same options always give the same rows.

Problems have causes, as they do in the real hub. A leaver whose change failed is
found still active the next morning, a failed joiner has no account, and a failed
mover has the wrong roles. Three patterns are planted for a reader to find:

* one calendar month in which the app was unreliable and many changes failed
* one department whose roles drift far more often than the others
* orphan accounts that take weeks to close early on and days by the end, except a
  few that nobody has claimed, which are still open

The patterns hold for any end date, because the demo script describes them.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta

from core.model import EmploymentStatus, EventType
from core.roles import RoleMappingRule, desired_roles
from hrsim.population import (
    FIRST_NAMES,
    INDIVIDUAL_JOBS,
    LAST_NAMES,
    generate_population,
    unique_email,
    worker_id_for,
)

DEPARTMENTS = ("ENG", "SAL", "FIN", "PPL", "SUP", "MKT")
DRIFTING_DEPARTMENT = "SUP"

# The outage fills one calendar month, because the report groups by calendar month.
# This many months before the end leaves normal months on both sides.
_OUTAGE_MONTHS_BEFORE_END = 4
_FAILURE_RATE = 0.03
_OUTAGE_FAILURE_RATE = 0.45

# How long before the end each orphan account that nobody claims is found.
_UNCLAIMED_DAYS_BEFORE_END = (74, 52, 38, 17, 4)

# Enough days for the patterns above, and enough people that someone can always
# move or leave.
_MIN_DAYS = 180
_MIN_PEOPLE = 50

_RUN_TIME = time(6, 0)
_SUCCEEDED, _FAILED = "succeeded", "failed"


@dataclass(frozen=True)
class HistoryOptions:
    """What to generate. ``end`` is the day of the last reconciliation run."""

    end: date
    seed: int = 42
    days: int = 365
    people: int = 400


@dataclass
class Person:
    """A row of ``dbo.person``, holding the person's state at the end."""

    person_id: int
    worker_id: str
    first_name: str
    last_name: str
    email: str
    department: str
    job_code: str
    status: EmploymentStatus
    version: int = 1


@dataclass(frozen=True)
class Batch:
    """A row of ``dbo.hr_ingest_batch``."""

    batch_id: str
    started_at: datetime
    finished_at: datetime
    rows_read: int
    events_created: int


@dataclass(frozen=True)
class Event:
    """A row of ``dbo.lifecycle_event``."""

    event_id: int
    person_id: int
    event_type: EventType
    batch_id: str
    version: int
    detected_at: datetime
    idempotency_key: str
    correlation_id: str


@dataclass(frozen=True)
class Operation:
    """A row of ``dbo.provisioning_operation``."""

    operation_id: int
    event_id: int | None
    person_id: int
    version: int | None
    action: str | None
    status: str
    attempts: int
    error: str | None
    correlation_id: str
    created_at: datetime
    completed_at: datetime


@dataclass
class Run:
    """A row of ``dbo.reconciliation_run``; ``counts`` is keyed by finding type."""

    run_id: int
    status: str
    correlation_id: str
    started_at: datetime
    finished_at: datetime
    error: str | None = None
    counts: dict[str, int] = field(default_factory=dict)


@dataclass
class Finding:
    """A row of ``dbo.reconciliation_finding``. ``in_app`` is False for the directory."""

    finding_id: int
    run_id: int
    last_seen_run_id: int
    finding_type: str
    subject_key: str
    person_id: int | None
    in_app: bool
    details: Mapping[str, object]
    resolution: str
    detected_at: datetime
    resolved_at: datetime | None = None
    note: str | None = None


@dataclass(frozen=True)
class Account:
    """A row of ``dbo.app_account``."""

    account_id: str
    user_name: str
    person_id: int | None
    is_active: bool
    roles: tuple[str, ...]
    last_seen_at: datetime


@dataclass(frozen=True)
class _Change:
    """One HR change, and whether the hub managed to apply it to the app."""

    person: Person
    kind: EventType
    old_roles: tuple[str, ...]
    applied: bool


@dataclass
class History:
    """Everything one generation produced, ready to insert."""

    people: list[Person] = field(default_factory=list)
    batches: list[Batch] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    operations: list[Operation] = field(default_factory=list)
    runs: list[Run] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    accounts: list[Account] = field(default_factory=list)


def generate_history(
    options: HistoryOptions, rules: Iterable[RoleMappingRule], app_id: int
) -> History:
    """Generate the history of one app and the directory.

    Args:
        options: Size, seed and end date.
        rules: The role mapping rules in force.
        app_id: The app the rules are read for.

    Raises:
        ValueError: If the period or the population is too small for the patterns.
    """
    if options.days < _MIN_DAYS:
        raise ValueError(f"days must be at least {_MIN_DAYS}")
    if options.people < _MIN_PEOPLE:
        raise ValueError(f"people must be at least {_MIN_PEOPLE}")
    return _Generator(options, list(rules), app_id).run()


class _Generator:
    def __init__(self, options: HistoryOptions, rules: list[RoleMappingRule], app_id: int) -> None:
        self._options = options
        self._rules = rules
        self._app_id = app_id
        self._rng = random.Random(options.seed)
        self._start = options.end - timedelta(days=options.days)
        self._out = History()
        self._emails: set[str] = set()
        # The run (by position) from which each subject has no unfinished finding.
        # Until then no second finding is opened for it and HR leaves it alone, so
        # one problem never overlaps another for the same person.
        self._free_from: dict[str, int] = {}
        # Changes no successful run has looked at yet.
        self._unchecked: list[_Change] = []
        self._known_roles = sorted({r.app_role for r in rules if r.app_id == app_id})

    def run(self) -> History:
        self._seed_people()
        self._schedule_runs()
        for index, run in enumerate(self._out.runs):
            day = run.started_at.date()
            # A run at 06:00 sees what happened the day before.
            if index:
                self._unchecked += self._hr_changes(index, day - timedelta(days=1))
            if run.status == _SUCCEEDED:
                self._reconcile(index, run)
                self._unchecked = []
        self._number_operations()
        self._count_findings()
        self._snapshot_accounts()
        return self._out

    # People and HR changes

    def _seed_people(self) -> None:
        workers = generate_population(
            self._options.people, self._options.seed, list(DEPARTMENTS), self._start
        )
        for number, w in enumerate(sorted(workers, key=lambda w: w.worker_id), start=1):
            self._emails.add(w.work_email)
            self._out.people.append(
                Person(
                    number, w.worker_id, w.first_name, w.last_name, w.work_email,
                    w.department, w.job_code, EmploymentStatus(w.employment_status),
                )
            )  # fmt: skip

    def _hr_changes(self, index: int, day: date) -> list[_Change]:
        """One working day of HR changes, before the run at ``index``."""
        if day.weekday() >= 5:
            return []
        kinds = [
            kind
            for kind, chance in (
                (EventType.JOINER, 0.55),
                (EventType.MOVER, 0.45),
                (EventType.LEAVER, 0.40),
            )
            for _ in range(2)
            if self._rng.random() < chance / 2
        ]
        if not kinds:
            return []
        started = self._at(day, time(self._rng.randint(8, 16), self._rng.randint(0, 59)))
        batch_id = self._uuid()
        changed: set[int] = set()
        changes: list[_Change] = []
        for offset, kind in enumerate(kinds):
            person, old_roles = self._apply_to_person(kind, index, changed)
            changed.add(person.person_id)
            detected = started + timedelta(seconds=2 + offset)
            event = Event(
                event_id=len(self._out.events) + 1,
                person_id=person.person_id,
                event_type=kind,
                batch_id=batch_id,
                version=person.version,
                detected_at=detected,
                idempotency_key=f"{person.worker_id}:{kind.value}:v{person.version}",
                correlation_id=self._uuid(),
            )
            self._out.events.append(event)
            no_change = kind is EventType.MOVER and self._roles(person) == old_roles
            changes.append(_Change(person, kind, old_roles, self._provision(event, no_change)))
        self._out.batches.append(
            Batch(
                batch_id, started, started + timedelta(seconds=2 + len(kinds)),
                len(self._out.people), len(kinds),
            )
        )  # fmt: skip
        return changes

    def _apply_to_person(
        self, kind: EventType, index: int, exclude: set[int]
    ) -> tuple[Person, tuple[str, ...]]:
        """Pick or create the person HR changes. Returns them and their old roles."""
        if kind is EventType.JOINER:
            number = len(self._out.people) + 1
            first, last = self._rng.choice(FIRST_NAMES), self._rng.choice(LAST_NAMES)
            person = Person(
                number, worker_id_for(number), first, last,
                unique_email(first, last, self._emails), self._rng.choice(DEPARTMENTS),
                self._rng.choice(INDIVIDUAL_JOBS), EmploymentStatus.ACTIVE,
            )  # fmt: skip
            self._out.people.append(person)
            return person, ()
        person = self._rng.choice(
            [
                p
                for p in self._out.people
                if p.status is EmploymentStatus.ACTIVE
                and p.job_code in INDIVIDUAL_JOBS
                and p.person_id not in exclude
                and not self._is_busy(p.worker_id, index)
            ]
        )
        old_roles = self._roles(person)
        person.version += 1
        if kind is EventType.MOVER:
            person.department = self._rng.choice([d for d in DEPARTMENTS if d != person.department])
        else:
            person.status = EmploymentStatus.TERMINATED
        return person, old_roles

    def _provision(self, event: Event, no_change: bool) -> bool:
        """Record what the hub did about an event. Returns whether it worked."""
        in_outage = _months_between(event.detected_at.date(), self._options.end) == (
            _OUTAGE_MONTHS_BEFORE_END
        )
        failed = self._rng.random() < (_OUTAGE_FAILURE_RATE if in_outage else _FAILURE_RATE)
        action = {
            EventType.JOINER: "create",
            EventType.MOVER: "update_roles",
            EventType.LEAVER: "deactivate",
        }[event.event_type]
        if no_change:
            action = "no_change"
        created = event.detected_at + timedelta(seconds=self._rng.randint(1, 4))
        status, attempts, error, seconds = _SUCCEEDED, 1, None, self._rng.randint(1, 3)
        if failed and (in_outage or self._rng.random() < 0.5):
            # The app never answered: ten deliveries, then the dead-letter queue.
            status, attempts, seconds = "dead_lettered", 50, self._rng.randint(300, 700)
            error = "HTTP 503 from the app: service unavailable"
        elif failed:
            status, error = _FAILED, "HTTP 400 from the app: invalid value for 'displayName'"
        self._out.operations.append(
            Operation(
                len(self._out.operations) + 1, event.event_id, event.person_id, event.version,
                None if failed else action, status, attempts, error, event.correlation_id,
                created, created + timedelta(seconds=seconds),
            )
        )  # fmt: skip
        return not failed

    # Reconciliation

    def _schedule_runs(self) -> None:
        # Failed runs leave a gap the next run catches up on. Never the first or
        # last run, which sets the report's "as of" moment, nor one that has to
        # find a planted orphan account.
        planted = {self._options.days - before for before in _UNCLAIMED_DAYS_BEFORE_END}
        candidates = [n for n in range(10, self._options.days - 10) if n not in planted]
        failed_days = set(self._rng.sample(candidates, 4))
        for number in range(self._options.days + 1):
            started = self._at(self._start + timedelta(days=number), _RUN_TIME)
            failed = number in failed_days
            self._out.runs.append(
                Run(
                    number + 1, _FAILED if failed else _SUCCEEDED, self._uuid(), started,
                    started + timedelta(seconds=self._rng.randint(20, 60)),
                    "downstream-app: could not list accounts: HTTP 503" if failed else None,
                )
            )  # fmt: skip

    def _reconcile(self, index: int, run: Run) -> None:
        for change in self._unchecked:
            person = change.person
            if change.applied:
                continue
            if change.kind is EventType.LEAVER:
                self._find(index, run, "leaver_active", person, {"user_name": person.email})
            elif change.kind is EventType.JOINER:
                self._find(
                    index, run, "missing_account", person,
                    {"reason": "no account", "work_email": person.email},
                    lasts_days=self._rng.randint(1, 9),
                )  # fmt: skip
            elif person.status.is_employed and self._roles(person) != change.old_roles:
                # The app still has the roles of the old department.
                roles, old = set(self._roles(person)), set(change.old_roles)
                self._find(
                    index, run, "role_drift", person, _drift(roles, old - roles, roles - old)
                )

        if self._rng.random() < 0.33:
            self._drift_by_hand(index, run)
        if self._rng.random() < 0.18:
            self._orphan(index, run, claimed=True)
        if self._options.days - index in _UNCLAIMED_DAYS_BEFORE_END:
            self._orphan(index, run, claimed=False)
        if self._rng.random() < 0.14:
            self._directory_mismatch(index, run)

    def _drift_by_hand(self, index: int, run: Run) -> None:
        """Someone granted a role directly in the app, bypassing the hub."""
        weights = {DRIFTING_DEPARTMENT: 6}
        people = [p for p in self._out.people if p.status.is_employed]
        person = self._rng.choices(people, [weights.get(p.department, 1) for p in people])[0]
        roles = self._roles(person)
        extra = [r for r in self._known_roles if r not in roles]
        self._find(
            index, run, "role_drift", person, _drift(roles, [self._rng.choice(extra)], [])
        )  # fmt: skip

    def _orphan(self, index: int, run: Run, *, claimed: bool) -> None:
        account_id = self._uuid()
        name = self._rng.choice(("contractor", "vendor", "service", "test"))
        user_name = unique_email(name, self._rng.choice(LAST_NAMES), self._emails)
        # Handling gets faster over the year: from about five weeks to about one.
        progress = index / self._options.days
        typical = 38 - 31 * progress
        lasts_days = max(1, round(self._rng.uniform(0.5, 1.5) * typical))
        self._find(
            index, run, "orphan_account", None,
            {"user_name": user_name, "external_id": None, "active": True},
            subject=f"account:{account_id}",
            lasts_days=lasts_days if claimed else self._options.days + 1,
            accepted=claimed and self._rng.random() < 0.15,
        )  # fmt: skip

    def _directory_mismatch(self, index: int, run: Run) -> None:
        person = self._rng.choice([p for p in self._out.people if p.status.is_employed])
        problem = self._rng.choice(
            (
                "employed in HR but has no directory account",
                "employed in HR but the directory account is disabled",
            )
        )
        self._find(
            index, run, "directory_mismatch", person,
            {"problem": problem, "user_principal_name": person.email},
            lasts_days=self._rng.randint(2, 21), in_app=False,
        )  # fmt: skip

    def _find(
        self, index: int, run: Run, finding_type: str, person: Person | None,
        details: Mapping[str, object], *, subject: str | None = None,
        lasts_days: int | None = None, accepted: bool = False, in_app: bool = True,
    ) -> None:  # fmt: skip
        """Open a finding and decide how it ends.

        ``lasts_days`` None means the hub fixes it itself, as ADR 0013 allows.
        """
        subject = subject or (person.worker_id if person else "")
        if self._is_busy(subject, index):
            return
        detected = run.started_at + timedelta(seconds=self._rng.randint(5, 12))
        finding = Finding(
            len(self._out.findings) + 1, run.run_id, run.run_id, finding_type, subject,
            person.person_id if person else None, in_app, details, "open", detected,
        )  # fmt: skip
        self._out.findings.append(finding)
        if lasts_days is None and person is not None:
            self._fix(index, finding, person)
        elif accepted:
            finding.resolution, finding.note = "accepted", "Approved exception (simulated)"
            finding.resolved_at = self._at(
                run.started_at.date() + timedelta(days=self._rng.randint(0, 3)), time(14, 20)
            )
            finding.last_seen_run_id = self._out.runs[-1].run_id
            if finding.resolved_at > self._out.runs[-1].started_at:
                finding.resolution, finding.note, finding.resolved_at = "open", None, None
        else:
            closing = self._next_success(index + (lasts_days or 1))
            self._close(finding, closing)
        finished = finding.resolution not in ("open", "accepted")
        # Run IDs start at 1 and positions at 0, so the last run that saw the
        # finding has the ID of the first position after it.
        self._free_from[subject] = finding.last_seen_run_id if finished else len(self._out.runs)

    def _fix(self, index: int, finding: Finding, person: Person) -> None:
        """Repair a finding through the app, retrying each run until it works."""
        attempt: int | None = index
        while attempt is not None:
            run = self._out.runs[attempt]
            finding.last_seen_run_id = run.run_id
            created = max(finding.detected_at, run.started_at) + timedelta(
                seconds=self._rng.randint(1, 5)
            )
            failed = self._rng.random() < 0.06
            action = "deactivate" if finding.finding_type == "leaver_active" else "update_roles"
            self._out.operations.append(
                Operation(
                    len(self._out.operations) + 1, None, person.person_id,
                    None if failed else person.version, None if failed else action,
                    _FAILED if failed else _SUCCEEDED, 1,
                    "HTTP 503 from the app: service unavailable" if failed else None,
                    run.correlation_id, created, created + timedelta(seconds=1),
                )
            )  # fmt: skip
            if not failed:
                finding.resolution = "auto_remediated"
                finding.resolved_at = created + timedelta(seconds=1)
                finding.note = f"fixed by reconciliation: {action}"
                return
            attempt = self._next_success(attempt + 1)

    def _close(self, finding: Finding, closing: int | None) -> None:
        """Close a finding in the run that no longer saw it, or leave it open."""
        if closing is None:
            finding.last_seen_run_id = self._out.runs[-1].run_id
            return
        run = self._out.runs[closing]
        # A failed run saw nothing, so it cannot be the last one that saw this.
        finding.last_seen_run_id = max(
            r.run_id for r in self._out.runs[finding.run_id - 1 : closing] if r.status == _SUCCEEDED
        )
        finding.resolution = "manually_resolved"
        finding.resolved_at = run.finished_at
        finding.note = f"no longer detected by reconciliation run {run.run_id}"

    def _next_success(self, index: int) -> int | None:
        for candidate in range(index, len(self._out.runs)):
            if self._out.runs[candidate].status == _SUCCEEDED:
                return candidate
        return None

    def _number_operations(self) -> None:
        """Number operations in time order, as the database would have done."""
        ordered = sorted(self._out.operations, key=lambda o: o.created_at)
        self._out.operations = [
            replace(operation, operation_id=number)
            for number, operation in enumerate(ordered, start=1)
        ]

    def _count_findings(self) -> None:
        """Each run counts every difference it saw, new or already known."""
        for finding in self._out.findings:
            for run in self._out.runs[finding.run_id - 1 : finding.last_seen_run_id]:
                if run.status == _SUCCEEDED:
                    run.counts[finding.finding_type] = run.counts.get(finding.finding_type, 0) + 1

    # Access at the end

    def _snapshot_accounts(self) -> None:
        last_run = self._out.runs[-1]
        unresolved = {
            (f.finding_type, f.subject_key): f
            for f in self._out.findings
            if f.resolution in ("open", "accepted") and f.in_app
        }
        for person in self._out.people:
            if ("missing_account", person.worker_id) in unresolved:
                continue
            roles = set(self._roles(person))
            drift = unresolved.get(("role_drift", person.worker_id))
            if drift is not None:
                roles |= set(_strings(drift.details["unexpected_roles"]))
                roles -= set(_strings(drift.details["missing_roles"]))
            still_active = ("leaver_active", person.worker_id) in unresolved
            self._out.accounts.append(
                Account(
                    self._uuid(), person.email, person.person_id,
                    person.status.is_employed or still_active, tuple(sorted(roles)),
                    last_run.started_at,
                )
            )  # fmt: skip
        for (finding_type, subject), finding in unresolved.items():
            if finding_type == "orphan_account":
                self._out.accounts.append(
                    Account(
                        subject.removeprefix("account:"), str(finding.details["user_name"]), None,
                        True, ("app.user",), last_run.started_at,
                    )
                )  # fmt: skip

    # Helpers

    def _is_busy(self, subject: str, index: int) -> bool:
        """Whether this subject still has an unfinished finding at a run."""
        return self._free_from.get(subject, 0) > index

    def _roles(self, person: Person) -> tuple[str, ...]:
        return desired_roles(self._rules, self._app_id, person.department, person.job_code)

    def _uuid(self) -> str:
        return str(uuid.UUID(int=self._rng.getrandbits(128), version=4))

    @staticmethod
    def _at(day: date, at: time) -> datetime:
        return datetime.combine(day, at, tzinfo=UTC)


def _months_between(earlier: date, later: date) -> int:
    return (later.year - earlier.year) * 12 + later.month - earlier.month


def _drift(
    desired: Iterable[str], unexpected: Iterable[str], missing: Iterable[str]
) -> dict[str, object]:
    return {
        "unexpected_roles": sorted(unexpected),
        "missing_roles": sorted(missing),
        "desired_roles": sorted(desired),
    }


def _strings(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []
