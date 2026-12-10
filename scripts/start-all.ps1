#Requires -Version 7
<#
.SYNOPSIS
    Starts the whole local system in the background: the Downstream App, the
    hub and the HR simulator, then prints where to open each page.

.DESCRIPTION
    The containers (SQL Server, Azurite, Service Bus emulator) must already be
    running: use dev-up.ps1, or dev-reset.ps1 -Seed 40 for a fresh population.
    Each component logs to .local/<name>.log. Stop everything with stop-all.ps1.

.EXAMPLE
    pwsh scripts/start-all.ps1
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment

# The app first, so the hub's first deliveries find it answering.
& (Join-Path $PSScriptRoot 'start-app.ps1') -Background
& (Join-Path $PSScriptRoot 'start-hub.ps1') -Background
& (Join-Path $PSScriptRoot 'start-hrsim.ps1') -Background

Write-Host ''
Write-Host 'Everything is running:'
Write-Host "  HR simulator      $($env:HRSIM_BASE_URL)/"
Write-Host "  Operator console  $($env:HUB_BASE_URL)/console/"
Write-Host "  App admin page    $($env:APP_BASE_URL)/admin"
Write-Host ''
Write-Host 'Run the demo scenarios with: pwsh scripts/run-scenarios.ps1'
Write-Host 'Stop with:                   pwsh scripts/stop-all.ps1'
