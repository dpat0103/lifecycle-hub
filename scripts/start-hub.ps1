#Requires -Version 7
<#
.SYNOPSIS
    Starts the Python hub (Azure Functions) locally with Azure Functions Core Tools.

.DESCRIPTION
    Settings come from .env through the environment; hub/local.settings.json is
    written with only the non-secret values the Functions host requires. The
    virtual environment's Python runs the functions, so install the requirements
    first (README). -Background logs to .local/hub.log.

.EXAMPLE
    pwsh scripts/start-hub.ps1 -Background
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
$hubDirectory = Join-Path $root 'hub'

$func = Get-Command func -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $func) { throw 'Azure Functions Core Tools (func) is not installed. See README.md.' }

# Run the Python worker with the virtual environment's Python, which has the hub's
# requirements. On Windows the host starts the worker through the "py" launcher,
# which picks the system Python unless a virtual environment is active, so make
# it active (VIRTUAL_ENV) and also name the executable in local.settings.json.
$python = Get-PythonPath
$env:VIRTUAL_ENV = Join-Path $root '.venv'
$env:languageWorkers__python__defaultExecutablePath = $python
$env:PATH = (Split-Path $python -Parent) + [IO.Path]::PathSeparator + $env:PATH

$settings = [ordered]@{
    IsEncrypted = $false
    Values      = [ordered]@{
        FUNCTIONS_WORKER_RUNTIME = 'python'
        AzureWebJobsStorage      = 'UseDevelopmentStorage=true'
        'languageWorkers:python:defaultExecutablePath' = $python
    }
    Host        = [ordered]@{ LocalHttpPort = [int]$env:HUB_PORT }
}
$settings | ConvertTo-Json | Set-Content -Path (Join-Path $hubDirectory 'local.settings.json')

if ($Background) {
    Start-LocalComponent -Name 'hub' -FilePath $func.Source -ArgumentList @('start', '--port', $env:HUB_PORT) `
        -WorkingDirectory $hubDirectory -HealthUri "$($env:HUB_BASE_URL)/api/health" -TimeoutSeconds 180
}
else {
    Set-Location $hubDirectory
    & $func.Source start --port $env:HUB_PORT
}
