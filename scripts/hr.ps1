#Requires -Version 7
<#
.SYNOPSIS
    Runs a simulated HR system command (hire, transfer, terminate, seed and so on).

.DESCRIPTION
    Passes every argument to the hrsim command line with the local settings loaded.
    Run "pwsh scripts/hr.ps1 --help" for the list of commands.

.EXAMPLE
    pwsh scripts/hr.ps1 seed --workers 40
.EXAMPLE
    pwsh scripts/hr.ps1 hire --department ENG --job IC2
.EXAMPLE
    pwsh scripts/hr.ps1 drop-file --bad-row unknown_department --bad-row invalid_date
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment

& (Get-PythonPath) -m hrsim @args
exit $LASTEXITCODE
