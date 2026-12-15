---
name: prepare-pr
description: Prepare the current branch for a pull request. Runs checks and the reviewer, drafts Conventional Commit messages and the PR description, and asks before pushing.
disable-model-invocation: true
allowed-tools: Bash(git status *) Bash(git diff *) Bash(git log *) Bash(git add *) Bash(git commit *) Bash(ruff *) Bash(pytest *) Bash(python -m pytest *) Bash(dotnet build *) Bash(dotnet test *) Bash(dotnet format *) PowerShell(git status *) PowerShell(git diff *) PowerShell(git log *) PowerShell(git add *) PowerShell(git commit *) PowerShell(ruff *) PowerShell(pytest *) PowerShell(python -m pytest *) PowerShell(dotnet build *) PowerShell(dotnet test *) PowerShell(dotnet format *)
---

Prepare the current branch for a pull request, following AGENTS.md Section 16.

1. **Confirm the branch** is not `main` and is named `<type>/<issue-number>-<short-description>`. If not, stop and tell the owner.
2. **Run the checks** that apply to what changed: `ruff check`, `ruff format --check` and `pytest` for Python, `dotnet format --verify-no-changes`, `dotnet build` and `dotnet test` for C#. If anything fails, stop and report.
3. **Run the `reviewer` subagent** on the changes. Fix anything under "Must fix" only after showing the owner, and report the rest.
4. **Commits:** if there are uncommitted changes, propose Conventional Commit messages with a body that explains why. Keep formatting changes separate from behavior changes. Commit after the owner agrees, with the owner's Git identity and no AI attribution (no `Co-authored-by` or `Assisted-by` trailers), unless the owner confirms it for that commit. Point out any trailer a tool added before pushing.
5. **Draft the PR description** using the shared template (`.github/pull_request_template.md` in dpat0103/.github, applied to this repository by GitHub). The plain-language summary must make sense to a non-technical reader. Link the issue with `Closes #<number>` and link any ADRs. Add no "Generated with" lines or other AI attribution. If the change alters the HR simulator, operator console or app admin pages, capture before-and-after screenshots with synthetic data and plan to attach them with `gh pr create --attach`.
6. **Show the owner** the commit list, the PR title (a Conventional Commit title, because PRs are squash merged) and the PR description.
7. Only when the owner says to, push the branch and open the pull request with `gh pr create`. Never merge. The owner reviews and merges.
