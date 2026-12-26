---
name: start-session
description: Orient at the start of a work session. Reads the brief, the roadmap and release plan, git state and open issues, then proposes the next task without writing code.
disable-model-invocation: true
---

Start a work session on Lifecycle Hub. Do not write or change any code in this step.

1. Read `AGENTS.md`, `docs/plans/roadmap.md` and the active release plan, if there is one.
2. Check the repository state: current branch, `git status`, and the last few commits on `main`.
3. If the GitHub CLI is available, list open issues for the current milestone with `gh issue list`. If it is not available or not signed in, say so and continue.
4. Check AGENTS.md Section 9 for open decisions that block upcoming tasks.

Then report briefly:
* **Where we are:** current release, completed tasks, current branch and any uncommitted work.
* **Next task:** the next task from the release plan (or writing that plan, if there is none), who leads it (owner-led, pair or delegable), and its acceptance criteria.
* **Blockers:** open decisions or setup steps the owner must handle first.
* **Proposal:** what you suggest doing in this session.

Wait for the owner to confirm before starting work.
