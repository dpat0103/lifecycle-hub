#Requires -Version 7
<#
.SYNOPSIS
    Fills the hub_demo database with about a year of simulated history for the
    Power BI report.

.DESCRIPTION
    Creates or updates hub_demo, a separate copy of the hub's schema (ADR 0025),
    and replaces its contents. The working databases are never touched. The same
    seed and end date always give the same data. The SQL Server container keeps no
    data after dev-down or dev-reset, so run this again after either.

    Extra arguments go to the generator: --end, --days, --people and --seed.

.EXAMPLE
    pwsh scripts/demo-history.ps1
.EXAMPLE
    pwsh scripts/demo-history.ps1 --end 2026-12-24 --seed 7
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
Set-Location (Get-RepoRoot)

& (Join-Path $PSScriptRoot 'db-migrate.ps1') -Suffix '_demo' -Systems hub
& (Get-PythonPath) -m history @args
exit $LASTEXITCODE
