#Requires -Version 7
<#
.SYNOPSIS
    Stops the local stack containers. Data is not kept between runs (no volumes).

.EXAMPLE
    pwsh scripts/dev-down.ps1
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
Set-Location (Get-RepoRoot)

docker compose down --remove-orphans
if ($LASTEXITCODE -ne 0) { throw 'docker compose down failed.' }
