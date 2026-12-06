[CmdletBinding()]
param(
    [ValidateSet('client', 'server')] [string] $Role = 'server',
    [int] $Port = 12213,
    [ValidateRange(1, 10000)] [int] $Tail = 100,
    [string] $Filter,
    [switch] $Errors
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
if (!$PSBoundParameters.ContainsKey('Port') -and (Test-Path -LiteralPath (Join-Path $repo 'local-profile.json'))) {
    $Port = (Get-Content -LiteralPath (Join-Path $repo 'local-profile.json') -Raw | ConvertFrom-Json).port
}
$log = Join-Path $repo "bin/LocalAutomation/$Port/$Role.log"
if ($Errors) { $log += '.err' }
$lines = Get-Content -LiteralPath $log -Tail $Tail
if ($Filter) { $lines | Select-String -SimpleMatch -Pattern $Filter | ForEach-Object Line }
else { $lines }
