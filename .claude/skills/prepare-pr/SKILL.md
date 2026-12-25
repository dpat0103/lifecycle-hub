---
name: prepare-pr
description: Take the current branch through a pull request to merge. Runs checks and the reviewer, drafts Conventional Commit messages and the PR description, then pushes, opens the pull request and merges it when the standards allow.
disable-model-invocation: true
allowed-tools: Bash(git status *) Bash(git diff *) Bash(git log *) Bash(git add *) Bash(git commit *) Bash(ruff *) Bash(pytest *) Bash(python -m pytest *) Bash(dotnet build *) Bash(dotnet test *) Bash(dotnet format *) PowerShell(git status *) PowerShell(git diff *) PowerShell(git log *) PowerShell(git add *) PowerShell(git commit *) PowerShell(ruff *) PowerShell(pytest *) PowerShell(python -m pytest *) PowerShell(dotnet build *) PowerShell(dotnet test *) PowerShell(dotnet format *)
---

Take the current branch through a pull request to merge, following AGENTS.md Section 16 and section 6 of the shared standards. If the owner asked to review first or not to merge, stop at that point.

1. **Confirm the branch** is not `main` and is named `<type>/<issue-number>-<short-description>`. If not, stop and tell the owner.
2. **Run the checks** that apply to what changed: `ruff check`, `ruff format --check` and `pytest` for Python, `dotnet format --verify-no-changes`, `dotnet build` and `dotnet test` for C#. If anything fails, stop and report.
3. **Run the `reviewer` subagent** on the changes. Fix anything under "Must fix", run the affected checks again, and report all findings to the owner.
4. **Commits:** if there are uncommitted changes, commit them with Conventional Commit messages and a body that explains why. Keep formatting changes separate from behavior changes. Commit with the owner's Git identity and no AI attribution (no `Co-authored-by` or `Assisted-by` trailers), unless the owner confirms it for that commit. Remove any trailer a tool added before pushing.
5. **Draft the PR description** using the shared template (`.github/pull_request_template.md` in dpat0103/.github, applied to this repository by GitHub). The plain-language summary must make sense to a non-technical reader. Link the issue with `Closes #<number>` and link any ADRs. Add no "Generated with" lines or other AI attribution. If the change alters the HR simulator, operator console or app admin pages, capture before-and-after screenshots with synthetic data and plan to attach them with `gh pr create --attach`.
6. **Tell the owner, then continue:** report the commit list, the PR title (a Conventional Commit title, because PRs are squash merged) and the PR description.
7. Push the branch and open the pull request with `gh pr create`.
8. **Merge** when every condition in section 6 of the shared standards is met: wait for CI (`gh pr checks <number> --watch`), then run `gh pr merge <number> --squash` and give the owner the link. GitHub does not enforce CI on this repository, so never merge while a check is pending or failing. If a condition is not met, leave the pull request open and say what is missing.
