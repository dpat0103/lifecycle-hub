#Requires -Version 7
<#
.SYNOPSIS
    Starts the simulated HR system's web page on http://localhost:$HRSIM_PORT.

.DESCRIPTION
    The page drives the same actions as scripts/hr.ps1: hire, transfer,
    terminate, rehire, leave of absence and dropping a nightly file. -Background
    logs to .local/hrsim.log.

.EXAMPLE
    pwsh scripts/start-hrsim.ps1 -Background
#>
[CmdletBinding()]
param(
    [switch] $Background
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
$root = Get-RepoRoot
$python = Get-PythonPath

if ($Background) {
    Start-LocalComponent -Name 'hrsim' -FilePath $python -ArgumentList @('-m', 'hrsim', 'serve') `
        -WorkingDirectory $root -HealthUri "$($env:HRSIM_BASE_URL)/health"
}
else {
    & $python -m hrsim serve
}
