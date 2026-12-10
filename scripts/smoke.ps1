#Requires -Version 7
<#
.SYNOPSIS
    Checks the local stack end to end: SQL Server, Blob Storage and Service Bus.

.EXAMPLE
    pwsh scripts/smoke.ps1
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
Set-Location (Get-RepoRoot)

& (Get-PythonPath) -m devstack.smoke
if ($LASTEXITCODE -ne 0) { throw 'Smoke check failed.' }
