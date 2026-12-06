[CmdletBinding()]
param([switch] $Register, [switch] $SkipDependencies, [string] $ServerName = 'ss14-gm')
$ErrorActionPreference = 'Stop'
$repo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../..'))
$venv = Join-Path $repo '.artifacts/gm-mcp-venv'
$python = Join-Path $venv 'Scripts/python.exe'
if (!(Test-Path -LiteralPath $python)) {
    & python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'MCP environment creation failed.' }
}
if (!$SkipDependencies) {
    $requirements = Join-Path $PSScriptRoot 'requirements.lock'
    if (!(Test-Path -LiteralPath $requirements)) { $requirements = Join-Path $PSScriptRoot 'requirements.txt' }
    & $python -m pip install --disable-pip-version-check -r $requirements
    if ($LASTEXITCODE -ne 0) { throw 'MCP dependency installation failed.' }
}
$server = Join-Path $PSScriptRoot 'server.py'
$backup = $null
if ($Register) {
    $codexDirectory = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path ([Environment]::GetFolderPath('UserProfile')) '.codex' }
    $config = Join-Path $codexDirectory 'config.toml'
    $registration = & $python (Join-Path $PSScriptRoot 'register.py') --config $config --command $python --server $server --name $ServerName | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0) { throw 'MCP registration failed; existing configuration was preserved.' }
    $backup = $registration.configBackup
}
[pscustomobject]@{name=$ServerName;python=$python;server=$server;registered=[bool]$Register;configBackup=$backup}
