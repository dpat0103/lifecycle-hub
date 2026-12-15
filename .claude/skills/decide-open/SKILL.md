---
name: decide-open
description: Present the options for an open design decision with honest tradeoffs, then record the owner's choice as an ADR and update AGENTS.md.
argument-hint: [decision number from AGENTS.md Section 9]
disable-model-invocation: true
---

Help the owner make open decision $ARGUMENTS from AGENTS.md Section 9.

**Part 1: present the options. Do not choose.**

1. Restate the decision in plain language and explain why it matters for this system.
2. List the realistic options, usually two or three. For each one:
   * How it works
   * Strengths
   * Weaknesses and failure modes
   * What it means for the code, tests and the Azure setup
   * Any Azure behavior that must be verified in the documentation, stated honestly
3. Name the questions the owner should answer to choose, for example how much complexity is acceptable or which failure is worse.
4. If asked for a recommendation, give one with reasons, and say clearly that the decision is the owner's.

Wait for the owner's decision and reasoning.

**Part 2: record it, after the owner decides.**

1. Draft an ADR in `docs/adr/` using `docs/adr/0000-template.md`, numbered after the highest existing ADR. Use the owner's reasoning in the owner's words where possible.
2. Move the item from AGENTS.md Section 9 to Section 10 with a one-line summary and a link to the ADR.
3. Show the owner both changes for review before committing.
