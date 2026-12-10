#Requires -Version 7
<#
.SYNOPSIS
    Runs the demo scenarios (AGENTS.md Section 12, 1 to 9) against the running
    local system and reports PASS or FAIL for each.

.DESCRIPTION
    Needs everything running (start-all.ps1). -Reset first rebuilds the stack
    with a fresh synthetic population of 40 and starts everything, which is
    how to prove the scenarios pass from a clean reset. The app-down scenario
    stops and restarts the Downstream App, so it takes about a minute longer.

.PARAMETER Scenario
    Names to run, for example joiner, drift. Default: all, in order.

.PARAMETER Reset
    Reset the stack, seed 40 workers and start everything first.

.EXAMPLE
    pwsh scripts/run-scenarios.ps1

.EXAMPLE
    pwsh scripts/run-scenarios.ps1 -Scenario joiner, mover

.EXAMPLE
    pwsh scripts/run-scenarios.ps1 -Reset
#>
[CmdletBinding()]
param(
    [ValidateSet('joiner', 'mover', 'leaver', 'app-down', 'duplicate', 'bad-row', 'drift', 'orphan', 'audit')]
    [string[]] $Scenario = @(),
    [switch] $Reset
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
Set-Location (Get-RepoRoot)

if ($Reset) {
    & (Join-Path $PSScriptRoot 'stop-all.ps1')
    & (Join-Path $PSScriptRoot 'dev-reset.ps1') -Seed 40
    & (Join-Path $PSScriptRoot 'start-all.ps1')
}

& (Get-PythonPath) -m scenarios @Scenario
if ($LASTEXITCODE -ne 0) { throw 'One or more scenarios failed.' }
