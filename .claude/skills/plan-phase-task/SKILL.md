---
name: plan-phase-task
description: Produce a reviewable plan for a task or issue before any code is written. Covers approach, alternatives, tradeoffs, files, tests and open decisions.
argument-hint: [issue number or release task id]
disable-model-invocation: true
---

Plan the work for: $ARGUMENTS

Do not write code in this step. If the argument is an issue number, read it with `gh issue view`. If it is a release task id such as T4, read it from the active release plan in `docs/plans/`.

Produce a plan with these sections:

1. **Goal in plain language:** two or three sentences a non-technical reader would understand.
2. **Approach:** how you would implement it, step by step.
3. **Alternatives considered:** at least one other reasonable approach and why you are not recommending it.
4. **Files to create or change:** with a one-line purpose for each.
5. **Tests:** which unit, contract or integration tests will prove it works, including edge cases.
6. **Dependencies:** any new package, with the reason and the alternative. Prefer none.
7. **Open decisions:** anything that depends on AGENTS.md Section 9. Do not choose for the owner.
8. **Who leads:** owner-led, pair or delegable per the release plan. For owner-led work, outline what the owner should write and how you will help.
9. **Size check:** if this will not fit in one reviewable pull request, propose how to split it.
10. **Branch name:** following AGENTS.md Section 16.

End by asking the owner to approve, change or reject the plan.
