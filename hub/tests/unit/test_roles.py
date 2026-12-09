"""Role mapping: union of matching rules, ordered by priority."""

from __future__ import annotations

from core.roles import RoleMappingRule, desired_roles

APP = 1
OTHER_APP = 2

RULES = [
    RoleMappingRule(APP, "app.user", priority=10),
    RoleMappingRule(APP, "deploy.engineer", department="ENG", priority=20),
    RoleMappingRule(APP, "tickets.admin", department="SUP", job_code="MGR1", priority=30),
    RoleMappingRule(APP, "tickets.agent", department="SUP", priority=20),
    RoleMappingRule(APP, "approvals.manager", job_code="MGR1", priority=50),
    RoleMappingRule(APP, "retired.role", department="ENG", is_active=False),
    RoleMappingRule(OTHER_APP, "other.role"),
]


def test_rule_with_no_conditions_applies_to_everyone() -> None:
    assert desired_roles(RULES, APP, "FIN", "IC1") == ("app.user",)


def test_department_rule_applies_only_to_that_department() -> None:
    assert desired_roles(RULES, APP, "ENG", "IC2") == ("app.user", "deploy.engineer")


def test_department_and_job_rule_needs_both_to_match() -> None:
    assert desired_roles(RULES, APP, "SUP", "IC1") == ("app.user", "tickets.agent")
    assert desired_roles(RULES, APP, "SUP", "MGR1") == (
        "app.user",
        "tickets.agent",
        "tickets.admin",
        "approvals.manager",
    )


def test_inactive_rules_and_other_apps_are_ignored() -> None:
    roles = desired_roles(RULES, APP, "ENG", "IC1")
    assert "retired.role" not in roles
    assert "other.role" not in roles


def test_role_from_several_rules_appears_once_at_its_best_priority() -> None:
    rules = [
        RoleMappingRule(APP, "reports.viewer", department="FIN", priority=40),
        RoleMappingRule(APP, "reports.viewer", job_code="DIR1", priority=5),
        RoleMappingRule(APP, "app.user", priority=10),
    ]
    assert desired_roles(rules, APP, "FIN", "DIR1") == ("reports.viewer", "app.user")


def test_no_rules_means_no_roles() -> None:
    assert desired_roles([], APP, "ENG", "IC1") == ()
