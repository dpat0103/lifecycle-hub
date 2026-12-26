---
name: end-session
description: Close a work session with a summary of what changed, tests added, decisions made, open questions and the next step, and keep the project docs current.
disable-model-invocation: true
---

Wrap up this work session.

1. Check `git status` and list any uncommitted work. Do not commit anything without the owner's approval.
2. Write a short session summary:
   * **Done:** what changed, in plain language
   * **Tests:** tests added or changed, and whether everything passes
   * **Decisions:** any decisions the owner made, and whether each has an ADR and is reflected in AGENTS.md Sections 9 and 10
   * **Open questions:** every `TODO(owner):` added this session, with file and line
   * **Bugs:** anything found that should become a bug issue
   * **Next:** the next task from the release plan
3. If a decision was made but AGENTS.md or the ADRs were not updated, propose those updates now.
4. If a release task is complete, propose marking it done in the release plan.
5. Suggest one thing the owner should be able to explain from this session's work, as practice for walking through the project later.
