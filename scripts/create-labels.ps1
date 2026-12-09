#Requires -Version 7
<#
.SYNOPSIS
    Creates the issue type labels from AGENTS.md Section 16 in the GitHub repository.

.DESCRIPTION
    Every issue carries exactly one type label. The script is safe to run more than
    once: --force updates a label that already exists instead of failing, so names,
    colors and descriptions stay in step with this file. GitHub's default labels are
    left alone; remove any you do not want in the repository settings.

    Requires the GitHub CLI (gh), signed in with access to the repository.

.PARAMETER Repository
    The repository as owner/name. Defaults to the repository of the current folder.

.EXAMPLE
    pwsh scripts/create-labels.ps1
#>
[CmdletBinding()]
param(
    [string] $Repository
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw 'The GitHub CLI (gh) is not installed or not on PATH.'
}

$labels = @(
    @{ Name = 'feature';  Color = '1d76db'; Description = 'New behavior or capability' }
    @{ Name = 'bug';      Color = 'd73a4a'; Description = 'Something behaves differently than it should' }
    @{ Name = 'chore';    Color = 'c5def5'; Description = 'Tooling, setup or maintenance with no behavior change' }
    @{ Name = 'docs';     Color = '0075ca'; Description = 'Documentation only' }
    @{ Name = 'decision'; Color = 'fbca04'; Description = 'An open design decision, closed with an ADR' }
    @{ Name = 'test';     Color = '0e8a16'; Description = 'Tests only' }
)

$repositoryArguments = if ($Repository) { @('--repo', $Repository) } else { @() }

foreach ($label in $labels) {
    gh label create $label.Name --color $label.Color --description $label.Description --force @repositoryArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Creating label '$($label.Name)' failed."
    }
}
