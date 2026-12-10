#Requires -Version 7
<#
.SYNOPSIS
    Stops the HR simulator, the hub and the Downstream App started by
    start-all.ps1. The containers keep running; dev-down.ps1 stops them.

.EXAMPLE
    pwsh scripts/stop-all.ps1
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment

foreach ($name in 'hrsim', 'hub', 'app') {
    Stop-LocalComponent -Name $name
}
