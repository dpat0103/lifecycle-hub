# Claude Code instructions

The project brief and all working rules live in AGENTS.md, shared with other coding tools:

@AGENTS.md

## Claude Code specifics

* Phase 2 (`docs/plans/phase-2-azure.md`) is paused and the Azure environment is deleted (ADR 0022). The project runs locally only, on the stack from `docs/plans/phase-1-local.md`. Read both at the start of every session; local work from later phases may continue, but do not deploy or plan Azure work unless the owner resumes Phase 2.
* Workflow commands in `.claude/skills/`:
  * `/start-session` at the start of every session
  * `/plan-phase-task <issue or task>` before any non-trivial change
  * `/decide-open <decision number>` for open decisions in AGENTS.md Section 9
  * `/explain <file or topic>` when the owner wants code explained
  * `/log-bug <description>` when a bug is found
  * `/prepare-pr` to prepare a pull request
  * `/end-session` at the end of every session
* These project skills are named so they do not clash with the owner's global `plan-task`, `decide` and `pr-ready` skills (which take precedence over same-named project skills) or with Claude Code's reserved `/ship`. Use the project versions in this repository.
* Before `/prepare-pr`, run the `reviewer` subagent on the current changes and fix or report what it finds.
* Never run Azure CLI commands that create, change or delete cloud resources. The owner runs all deployments.
* Never read or print `.env` files or credentials.

## Development environment

* The owner develops on **native Windows** (not WSL) with Docker Desktop, Git for Windows and PowerShell 7. Commands may run through Git Bash or PowerShell, so prefer commands that work in both, such as `git`, `python`, `dotnet`, `docker compose` and `gh`.
* **Developer scripts are PowerShell 7 (`.ps1`, run with `pwsh`)**, never bash-only. PowerShell 7 also runs on Linux, so the same scripts work in GitHub Actions.
* In Azure, the hub and the app run on **Linux**. All code must be cross-platform: use `pathlib` in Python and `Path.Combine` in C#, never hard-coded path separators or drive letters, and never rely on case-insensitive file names.
* Line endings are normalized to LF by `.gitattributes`. Shell scripts used inside containers must stay LF.
* The Python virtual environment lives at `.venv` in the repo root. On Windows it is activated with `.venv\Scripts\Activate.ps1`.
