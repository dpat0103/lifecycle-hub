#Requires -Version 7
<#
.SYNOPSIS
    Creates the hr, hub and app databases and applies any versioned SQL scripts
    they have not seen yet (ADR 0010).

.DESCRIPTION
    Scripts live in db/<database>/V<NNN>__<description>.sql and run in name order.
    Each applied script is recorded in dbo.schema_version, so running this again
    only applies new scripts. Applied scripts must never be edited; add a new one.
    Runs sqlcmd inside the SQL Server container, so the host needs no SQL client.

.PARAMETER Suffix
    Appended to each database name, for example _test creates hr_test, hub_test
    and app_test for the integration tests.

.EXAMPLE
    pwsh scripts/db-migrate.ps1
#>
[CmdletBinding()]
param(
    [string] $Suffix = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'modules' 'LocalStack.psm1') -Force
Import-LocalEnvironment
Set-Location (Get-RepoRoot)

if ($Suffix -notmatch '^[A-Za-z0-9_]*$') { throw 'Suffix may contain only letters, digits and underscores.' }

foreach ($system in @('hr', 'hub', 'app')) {
    $database = "$system$Suffix"
    Invoke-ContainerSql -Database 'master' -Query "IF DB_ID(N'$database') IS NULL CREATE DATABASE [$database];" | Out-Null
    Invoke-ContainerSql -Database $database -Query @'
IF OBJECT_ID(N'dbo.schema_version') IS NULL
    CREATE TABLE dbo.schema_version (
        script_name NVARCHAR(200) NOT NULL CONSTRAINT pk_schema_version PRIMARY KEY,
        applied_at DATETIME2(3) NOT NULL CONSTRAINT df_schema_version_applied_at DEFAULT SYSUTCDATETIME()
    );
'@ | Out-Null

    $applied = @(Invoke-ContainerSql -Database $database -Query 'SELECT script_name FROM dbo.schema_version;' |
        ForEach-Object { "$_".Trim() } | Where-Object { $_ })

    $scripts = Get-ChildItem -Path (Join-Path 'db' $system) -Filter 'V*.sql' -ErrorAction SilentlyContinue | Sort-Object Name
    foreach ($script in $scripts) {
        if ($applied -contains $script.Name) { continue }
        Write-Host "Applying $system/$($script.Name) to $database"
        Invoke-ContainerSql -Database $database -InputFile "/db/$system/$($script.Name)" | Out-Null
        $escaped = $script.Name.Replace("'", "''")
        Invoke-ContainerSql -Database $database -Query "INSERT INTO dbo.schema_version (script_name) VALUES (N'$escaped');" | Out-Null
    }
}
Write-Host "Databases are up to date$(if ($Suffix) { " (suffix $Suffix)" })."
