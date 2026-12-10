#Requires -Version 7
<#
.SYNOPSIS
    Stops the hub started with start-hub.ps1 -Background.

.EXAMPLE
    pwsh scripts/stop-hub.ps1
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
Stop-LocalComponent -Name 'hub'
