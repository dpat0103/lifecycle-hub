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

dotnet build (Join-Path $root 'app') --nologo -v quiet
if ($LASTEXITCODE -ne 0) { throw 'Building the Downstream App failed.' }
# Running the built DLL directly (rather than "dotnet run") gives one process, so
# its recorded process ID is the app itself and stopping it is reliable.
$dll = Join-Path $root 'app' 'bin' 'Debug' 'net10.0' 'LifecycleHub.DownstreamApp.dll'

if ($Background) {
    Start-LocalComponent -Name 'app' -FilePath 'dotnet' -ArgumentList @("`"$dll`"") `
        -WorkingDirectory (Join-Path $root 'app') -HealthUri "$($env:APP_BASE_URL)/health"
}
else {
    Set-Location (Join-Path $root 'app')
    dotnet $dll
}
