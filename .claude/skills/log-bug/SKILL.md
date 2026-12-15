---
name: log-bug
description: Turn a discovered bug into a well-formed bug issue with reproduction steps, then guide the fix with a root cause and a regression test.
argument-hint: [short description of the bug]
disable-model-invocation: true
---

A bug was found: $ARGUMENTS

1. **Reproduce it.** Find the smallest set of steps or the smallest test that shows the bug. Do not fix anything yet.
2. **Draft the bug issue** using `.github/ISSUE_TEMPLATE/bug.md`:
   * Summary in plain language
   * Steps to reproduce
   * Expected behavior
   * Actual behavior, with relevant log lines and the correlation ID if there is one
   * Suspected area of the code
3. Show the draft to the owner. Create it with `gh issue create` only after the owner approves.
4. **Find the root cause** and explain it to the owner before proposing a fix.
5. **Propose the fix** with `/plan-phase-task` style reasoning if it is not trivial.
6. After the fix, make sure there is a **regression test** that fails without the fix and passes with it, and add the root cause to the issue.
