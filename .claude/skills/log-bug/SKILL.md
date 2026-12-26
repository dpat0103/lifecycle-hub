---
name: log-bug
description: Turn a discovered bug into a well-formed bug issue with reproduction steps, then guide the fix with a root cause and a regression test.
argument-hint: [short description of the bug]
disable-model-invocation: true
---

A bug was found: $ARGUMENTS

1. **Reproduce it.** Find the smallest set of steps or the smallest test that shows the bug. Do not fix anything yet.
2. **Draft the bug issue** following the shared Bug form (`.github/ISSUE_TEMPLATE/bug.yml` in dpat0103/.github, applied to this repository by GitHub):
   * What happened, in plain language, with relevant log lines and the correlation ID if there is one
   * Steps to reproduce
   * What should happen
   * Version, commit or environment (local stack or Azure `dev`)
   * How it was found (normal use, a test, or deliberately breaking the system) and the suspected area of the code
3. Show the draft to the owner. Create it with `gh issue create --label type:bug` and the current release milestone only after the owner approves.
4. **Find the root cause** and explain it to the owner before proposing a fix.
5. **Propose the fix** with `/plan-phase-task` style reasoning if it is not trivial.
6. After the fix, make sure there is a **regression test** that fails without the fix and passes with it, and add the root cause to the issue.
