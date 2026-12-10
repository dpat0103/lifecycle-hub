#Requires -Version 7
<#
.SYNOPSIS
    Stops the HR simulator page started with start-hrsim.ps1 -Background.

.EXAMPLE
    pwsh scripts/stop-hrsim.ps1
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
Stop-LocalComponent -Name 'hrsim'
