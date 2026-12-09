---
name: explain
description: Explain a file, function, change or concept at two levels, plain language first and then technical detail, including why it was built that way and how it can fail.
argument-hint: [file path, function, or topic]
disable-model-invocation: true
---

Explain: $ARGUMENTS

Read the relevant code first. Then explain in this order:

1. **In plain language:** what it does and why the system needs it, for someone who is barely technical. Use an everyday analogy only if it genuinely helps.
2. **How it works:** walk through the flow step by step, referencing specific functions and lines.
3. **Why it is built this way:** the design choices, the alternatives that were rejected, and any related ADR.
4. **How it can fail:** what happens with bad input, duplicates, out-of-order messages, an unavailable dependency or a crash halfway through, and how the code handles each.
5. **C# notes:** if the code is C#, explain any idiom that differs from Python, such as dependency injection, async/await, nullable reference types, LINQ or middleware.
6. **Check your understanding:** end with two or three questions the owner should be able to answer about this code, such as questions an interviewer might ask. Do not answer them unless asked.

Do not change any files.
