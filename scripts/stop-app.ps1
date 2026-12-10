#Requires -Version 7
<#
.SYNOPSIS
    Stops the Downstream App started with start-app.ps1 -Background.

.EXAMPLE
    pwsh scripts/stop-app.ps1
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
Stop-LocalComponent -Name 'app'
