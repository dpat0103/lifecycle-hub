# How AI coding assistants are used in this project

This project is built with AI coding assistants (Claude Code and Codex). The owner makes every design decision and reviews every change. The assistants speed up implementation. This document explains the setup so anyone reading the repository can see how the work was done.

## Principles

* **The owner decides.** Open design questions are listed in `AGENTS.md` Section 9. Assistants present options and tradeoffs but do not choose. Each decision is recorded as an ADR in `docs/adr/`.
* **Propose before building.** Non-trivial work starts with a written plan: approach, alternatives, tests and risks.
* **The core logic is owner-led.** Schemas, change detection, idempotency, ordering, reconciliation rules and the SCIM PATCH handler are written first by the owner, then reviewed with the assistant.
* **Everything is reviewed.** Every change goes through a pull request, and a reviewer agent checks it against the project rules. Once that review and CI pass, an assistant may merge it for the owner, who can ask to review any change first.
* **Nothing touches the cloud without the owner.** Assistants write infrastructure code but cannot deploy or change Azure resources.

## The setup

* `AGENTS.md`: the project brief and working rules, read by every assistant.
* `CLAUDE.md`: imports `AGENTS.md` and adds Claude Code specific notes.
* `.claude/settings.json`: permission rules. Routine checks run freely, pushes and pull requests ask first, and destructive commands, cloud changes and reading secrets are blocked.
* `.claude/skills/`: workflow commands for starting a session, planning a task, making a decision, explaining code, logging a bug, preparing a pull request and ending a session.
* `.claude/agents/reviewer.md`: a read-only reviewer that checks changes against the project rules.

## Work types

Each task in a phase plan is marked as one of:

* **Owner-led:** the owner writes the first version, the assistant reviews and helps test.
* **Pair:** the assistant proposes, the owner approves, then the assistant implements in small explained steps.
* **Delegable:** routine work such as scaffolding, infrastructure templates, test fixtures and CI, implemented by the assistant after an approved plan and reviewed in full by the owner.
