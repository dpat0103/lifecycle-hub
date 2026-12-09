#Requires -Version 7
<#
.SYNOPSIS
    Starts the local stack (SQL Server, Azurite, Service Bus emulator) and brings
    the databases up to date.

.DESCRIPTION
    Safe to run again: containers that are already running are left alone and only
    new migration scripts are applied. Start the hub, app and HR simulator afterwards
    with scripts/start-all.ps1.

.EXAMPLE
    pwsh scripts/dev-up.ps1
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
Set-Location (Get-RepoRoot)

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { throw 'Docker is not installed or not on PATH.' }
docker info --format '{{.ServerVersion}}' *> $null
if ($LASTEXITCODE -ne 0) { throw 'Docker is not running. Start Docker Desktop and try again.' }

Write-Host 'Starting containers...'
docker compose up --detach --wait sqlserver azurite
if ($LASTEXITCODE -ne 0) { throw 'SQL Server or Azurite did not become healthy. See: docker compose logs' }
docker compose up --detach servicebus
if ($LASTEXITCODE -ne 0) { throw 'The Service Bus emulator did not start. See: docker compose logs servicebus' }
Wait-HttpOk -Uri 'http://localhost:5300/health' -Name 'Service Bus emulator' -TimeoutSeconds 180

& (Join-Path $PSScriptRoot 'db-migrate.ps1')

Write-Host ''
Write-Host 'Local stack is up. Next: pwsh scripts/start-all.ps1'
