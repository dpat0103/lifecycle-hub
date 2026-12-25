#Requires -Version 7
<#
.SYNOPSIS
    Runs the integration tests against separate *_test databases on the local stack.

.DESCRIPTION
    Creates or updates hr_test, hub_test and app_test, then runs the Python tests
    marked `integration` and the C# tests that need SQL Server. The dev databases
    are never touched. Requires `pwsh scripts/dev-up.ps1` first.

.EXAMPLE
    pwsh scripts/test-integration.ps1
#>
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
Set-Location (Get-RepoRoot)

& (Join-Path $PSScriptRoot 'db-migrate.ps1') -Suffix '_test'

$env:TEST_HR_SQL_CONNECTION = Get-OdbcConnectionString -Database 'hr_test'
$env:TEST_HUB_SQL_CONNECTION = Get-OdbcConnectionString -Database 'hub_test'
$env:TEST_REPORTING_SQL_CONNECTION = 'Driver={ODBC Driver 18 for SQL Server};Server=localhost,1433;' +
    "Database=hub_test;UID=lifecyclehub_report;PWD=$($env:REPORTING_SQL_PASSWORD);Encrypt=yes;TrustServerCertificate=yes"
$env:TEST_APP_SQL_CONNECTION = "Server=localhost,1433;Database=app_test;User Id=sa;" +
    "Password=$($env:MSSQL_SA_PASSWORD);Encrypt=True;TrustServerCertificate=True"

& (Get-PythonPath) -m pytest -m integration
$pythonExit = $LASTEXITCODE

dotnet test --nologo
$dotnetExit = $LASTEXITCODE

if ($pythonExit -ne 0 -or $dotnetExit -ne 0) { throw 'Integration tests failed.' }
Write-Host 'All integration tests passed.'
