#Requires -Version 7
<#
.SYNOPSIS
    Tears the local stack down, clears local state and brings it back up empty.

.DESCRIPTION
    Removes the containers, the Azurite and Service Bus state they held, and the
    files under .local (the fake directory and process IDs). Stop the hub, app and
    HR simulator first (scripts/stop-all.ps1) so nothing writes during the reset.

.PARAMETER Seed
    After the reset, seed this many synthetic HR workers. 0 skips seeding.

.EXAMPLE
    pwsh scripts/dev-reset.ps1 -Seed 40
#>
[CmdletBinding()]
param(
    [int] $Seed = 0
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
Set-Location (Get-RepoRoot)

docker compose down --volumes --remove-orphans
if ($LASTEXITCODE -ne 0) { throw 'docker compose down failed.' }

# Only files this project writes live in .local, so clearing it is safe.
Get-ChildItem -Path $env:LOCAL_STATE_DIR -File -ErrorAction SilentlyContinue | Remove-Item -Force

& (Join-Path $PSScriptRoot 'dev-up.ps1')

if ($Seed -gt 0) {
    & (Get-PythonPath) -m hrsim seed --workers $Seed
    if ($LASTEXITCODE -ne 0) { throw 'Seeding the HR population failed.' }
}
