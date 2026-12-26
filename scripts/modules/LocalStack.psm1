#Requires -Version 7
<#
.SYNOPSIS
    Shared helpers for the local development scripts: loading .env, deriving the
    connection settings every component reads, and talking to the local containers.

.DESCRIPTION
    Every component (hub, Downstream App, HR simulator, scenarios) reads its settings
    from environment variables. This module is the one place that turns .env into
    those variables, so the names cannot drift between scripts.
#>

Set-StrictMode -Version Latest

function Get-RepoRoot {
    <# Returns the repository root, the parent of the scripts folder. #>
    return (Resolve-Path (Join-Path $PSScriptRoot '..' '..')).Path
}

function Import-LocalEnvironment {
    <#
    .SYNOPSIS
        Loads .env into the current process and sets the derived settings.
    .DESCRIPTION
        Creates .env from .env.example on first use. Values already set in the
        process environment win over .env, so CI or a developer can override one.
        .env.example is read last, so a setting added after .env was created still
        gets its local default.
    #>
    $root = Get-RepoRoot
    $envFile = Join-Path $root '.env'
    if (-not (Test-Path $envFile)) {
        Copy-Item (Join-Path $root '.env.example') $envFile
        Write-Host 'Created .env from .env.example (local development values only).'
    }
    foreach ($line in @(Get-Content $envFile) + @(Get-Content (Join-Path $root '.env.example'))) {
        $trimmed = $line.Trim()
        if ($trimmed -eq '' -or $trimmed.StartsWith('#')) { continue }
        $separator = $trimmed.IndexOf('=')
        if ($separator -lt 1) { continue }
        $name = $trimmed.Substring(0, $separator).Trim()
        $value = $trimmed.Substring($separator + 1).Trim()
        if (-not [Environment]::GetEnvironmentVariable($name)) {
            [Environment]::SetEnvironmentVariable($name, $value)
        }
    }
    Set-DerivedSettings -Root $root
}

function Get-OdbcConnectionString {
    <# ODBC connection string for the Python components (pyodbc). #>
    param([Parameter(Mandatory)] [string] $Database)
    return "Driver={ODBC Driver 18 for SQL Server};Server=localhost,1433;Database=$Database;" +
        "UID=sa;PWD=$($env:MSSQL_SA_PASSWORD);Encrypt=yes;TrustServerCertificate=yes"
}

function Set-DerivedSettings {
    param([Parameter(Mandatory)] [string] $Root)
    # Locally everything connects as sa. Least-privilege identities arrive with
    # managed identity if Azure resumes; this is a local-only shortcut.
    $env:HR_SQL_CONNECTION = Get-OdbcConnectionString -Database 'hr'
    $env:HUB_SQL_CONNECTION = Get-OdbcConnectionString -Database 'hub'
    $env:HISTORY_SQL_CONNECTION = Get-OdbcConnectionString -Database 'hub_demo'
    $env:ConnectionStrings__App = "Server=localhost,1433;Database=app;User Id=sa;" +
        "Password=$($env:MSSQL_SA_PASSWORD);Encrypt=True;TrustServerCertificate=True"
    # The emulator ignores the key, but the connection string format requires one.
    $env:SERVICEBUS_CONNECTION = 'Endpoint=sb://localhost;SharedAccessKeyName=RootManageSharedAccessKey;' +
        'SharedAccessKey=SAS_KEY_VALUE;UseDevelopmentEmulator=true;'
    $env:STORAGE_CONNECTION = 'UseDevelopmentStorage=true'
    $env:HR_DROP_CONTAINER = 'hr-drop'
    $env:LIFECYCLE_TOPIC = 'lifecycle-events'
    $env:APP_BASE_URL = "http://localhost:$($env:APP_PORT)"
    $env:HUB_BASE_URL = "http://localhost:$($env:HUB_PORT)"
    $env:HRSIM_BASE_URL = "http://localhost:$($env:HRSIM_PORT)"
    $env:LOCAL_STATE_DIR = Join-Path $Root '.local'
    $env:FAKE_DIRECTORY_PATH = Join-Path $Root '.local' 'fake-directory.json'
    # Timer schedules (NCRONTAB with seconds). Frequent locally so changes show up
    # quickly in a demo; .env can override them.
    if (-not $env:HR_INGEST_SCHEDULE) { $env:HR_INGEST_SCHEDULE = '*/30 * * * * *' }
    if (-not $env:RECONCILIATION_SCHEDULE) { $env:RECONCILIATION_SCHEDULE = '0 */15 * * * *' }
    $env:PYTHONPATH = (Join-Path $Root 'hub') + [IO.Path]::PathSeparator + (Join-Path $Root 'tools')
    New-Item -ItemType Directory -Force -Path $env:LOCAL_STATE_DIR | Out-Null
}

function Get-PythonPath {
    <# The virtual environment's Python, which has the hub and tools dependencies. #>
    $root = Get-RepoRoot
    foreach ($candidate in @(
            (Join-Path $root '.venv' 'Scripts' 'python.exe'),
            (Join-Path $root '.venv' 'bin' 'python'))) {
        if (Test-Path $candidate) { return $candidate }
    }
    throw 'No .venv found. Create it as described in README.md (python -m venv .venv).'
}

function Invoke-ContainerSql {
    <#
    .SYNOPSIS
        Runs SQL through sqlcmd inside the SQL Server container and returns its output.
    .PARAMETER InputFile
        A path inside the container, for example /db/hub/V001__schema.sql.
    #>
    param(
        [Parameter(Mandatory)] [string] $Database,
        [string] $Query,
        [string] $InputFile
    )
    # -I turns QUOTED_IDENTIFIER on, which filtered indexes require (sqlcmd defaults it off).
    $arguments = @('compose', 'exec', '-T', '-e', "SQLCMDPASSWORD=$($env:MSSQL_SA_PASSWORD)", 'sqlserver',
        '/opt/mssql-tools18/bin/sqlcmd', '-S', 'localhost', '-U', 'sa', '-C', '-b', '-I', '-d', $Database,
        '-h', '-1', '-W')
    if ($InputFile) { $arguments += @('-i', $InputFile) }
    elseif ($Query) { $arguments += @('-Q', "SET NOCOUNT ON; $Query") }
    else { throw 'Give -Query or -InputFile.' }
    $output = & docker @arguments 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "sqlcmd failed on database '$Database':`n$($output -join "`n")"
    }
    return $output
}

function Wait-HttpOk {
    <# Polls a URL until it answers with a success status or the timeout passes. #>
    param(
        [Parameter(Mandatory)] [string] $Uri,
        [Parameter(Mandatory)] [string] $Name,
        [int] $TimeoutSeconds = 120
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            Invoke-WebRequest -Uri $Uri -TimeoutSec 5 | Out-Null
            Write-Host "$Name is ready."
            return
        }
        catch {
            Start-Sleep -Seconds 2
        }
    }
    throw "$Name did not become ready at $Uri within $TimeoutSeconds seconds."
}

function Start-LocalComponent {
    <#
    .SYNOPSIS
        Starts one component (app, hub, HR simulator) in the background, logging to
        .local/<name>.log and recording its process ID in .local/<name>.pid.
    .DESCRIPTION
        Returns once the health URL answers. If a recorded process is still
        running, the component is assumed to be up and is left alone.
    #>
    param(
        [Parameter(Mandatory)] [string] $Name,
        [Parameter(Mandatory)] [string] $FilePath,
        [string[]] $ArgumentList = @(),
        [Parameter(Mandatory)] [string] $WorkingDirectory,
        [Parameter(Mandatory)] [string] $HealthUri,
        [int] $TimeoutSeconds = 120
    )
    $pidFile = Join-Path $env:LOCAL_STATE_DIR "$Name.pid"
    if (Get-LocalComponentProcess -Name $Name) {
        Write-Host "$Name is already running."
        return
    }
    $process = Start-Process -FilePath $FilePath -ArgumentList $ArgumentList -WorkingDirectory $WorkingDirectory `
        -RedirectStandardOutput (Join-Path $env:LOCAL_STATE_DIR "$Name.log") `
        -RedirectStandardError (Join-Path $env:LOCAL_STATE_DIR "$Name.err.log") `
        -NoNewWindow -PassThru
    Set-Content -Path $pidFile -Value $process.Id
    try {
        Wait-HttpOk -Uri $HealthUri -Name $Name -TimeoutSeconds $TimeoutSeconds
    }
    catch {
        Stop-LocalComponent -Name $Name
        throw "$Name did not start. See .local/$Name.log and .local/$Name.err.log. $_"
    }
}

function Get-LocalComponentProcess {
    <# The running process recorded for a component, or nothing. #>
    param([Parameter(Mandatory)] [string] $Name)
    $pidFile = Join-Path $env:LOCAL_STATE_DIR "$Name.pid"
    if (-not (Test-Path $pidFile)) { return $null }
    $recorded = [int](Get-Content $pidFile -Raw)
    return Get-Process -Id $recorded -ErrorAction SilentlyContinue
}

function Stop-LocalComponent {
    <# Stops a component started by Start-LocalComponent, including child processes. #>
    param([Parameter(Mandatory)] [string] $Name)
    $process = Get-LocalComponentProcess -Name $Name
    if ($process) {
        # Kill(true) ends the whole process tree, which matters for launchers such
        # as func.cmd that start the real host as a child process.
        $process.Kill($true)
        $process.WaitForExit(10000) | Out-Null
        Write-Host "Stopped $Name."
    }
    Remove-Item -Path (Join-Path $env:LOCAL_STATE_DIR "$Name.pid") -ErrorAction SilentlyContinue
}

Export-ModuleMember -Function Get-RepoRoot, Import-LocalEnvironment, Get-OdbcConnectionString,
    Get-PythonPath, Invoke-ContainerSql, Wait-HttpOk, Start-LocalComponent, Get-LocalComponentProcess,
    Stop-LocalComponent
