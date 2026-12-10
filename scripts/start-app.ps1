#Requires -Version 7
<#
.SYNOPSIS
    Builds and starts the C# Downstream App against the local app database.

.DESCRIPTION
    Runs in the Development environment with the development-only SCIM token from
    .env (ADR 0011). By default it runs in the foreground; -Background starts it as
    a background process logging to .local/app.log, which the scenarios use to stop
    and restart the app.

.EXAMPLE
    pwsh scripts/start-app.ps1 -Background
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

$env:ASPNETCORE_ENVIRONMENT = 'Development'
$env:ASPNETCORE_URLS = $env:APP_BASE_URL
$env:Scim__DevAuth__Token = $env:SCIM_DEV_TOKEN

# The app runs from its own copy in .local/app-run, not from app/bin, so building
# or testing the solution while the app is running does not fail on a locked DLL.
Stop-LocalComponent -Name 'app'
$runDirectory = Join-Path $env:LOCAL_STATE_DIR 'app-run'
dotnet publish (Join-Path $root 'app') --nologo -v quiet -c Debug -o $runDirectory
if ($LASTEXITCODE -ne 0) { throw 'Building the Downstream App failed.' }
# Running the DLL directly (rather than "dotnet run") gives one process, so its
# recorded process ID is the app itself and stopping it is reliable.
$dll = Join-Path $runDirectory 'LifecycleHub.DownstreamApp.dll'

if ($Background) {
    Start-LocalComponent -Name 'app' -FilePath 'dotnet' -ArgumentList @("`"$dll`"") `
        -WorkingDirectory $runDirectory -HealthUri "$($env:APP_BASE_URL)/health"
}
else {
    Set-Location $runDirectory
    dotnet $dll
}
