"""Role mapping: which app roles a person should hold.

A person holds the union of the roles from every active rule whose department
and job code match theirs, where a rule with no department or no job code
matches any value. Priority only orders the result so it is stable and readable.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class RoleMappingRule:
    """One access policy rule from ``hub.role_mapping_rule``."""

    app_id: int
    app_role: str
    department: str | None = None
    job_code: str | None = None
    priority: int = 100
    is_active: bool = True

    def matches(self, department: str, job_code: str) -> bool:
        """Whether this rule applies to a person with this department and job."""
        return (
            self.is_active
            and (self.department is None or self.department == department)
            and (self.job_code is None or self.job_code == job_code)
        )


def desired_roles(
    rules: Iterable[RoleMappingRule], app_id: int, department: str, job_code: str
) -> tuple[str, ...]:
    """Compute the roles a person should hold in one app.

    Args:
        rules: All role mapping rules; rules for other apps are ignored.
        app_id: The app to compute roles for.
        department: The person's department code.
        job_code: The person's job code.

    Returns:
        Role names without duplicates, ordered by the lowest matching rule
        priority and then by name.
    """
    best_priority: dict[str, int] = {}
    for rule in rules:
        if rule.app_id != app_id or not rule.matches(department, job_code):
            continue
        current = best_priority.get(rule.app_role)
        if current is None or rule.priority < current:
            best_priority[rule.app_role] = rule.priority
    return tuple(sorted(best_priority, key=lambda role: (best_priority[role], role)))
