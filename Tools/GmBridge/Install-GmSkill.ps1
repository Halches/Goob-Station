[CmdletBinding()]
param([string] $Destination = (Join-Path ([Environment]::GetFolderPath('UserProfile')) '.codex/skills/ss14-gm-client'))
$ErrorActionPreference = 'Stop'
$source = Join-Path $PSScriptRoot 'skill/ss14-gm-client'
$resolved = [IO.Path]::GetFullPath($Destination)
if (Test-Path -LiteralPath $resolved) {
    $backupRoot = Join-Path ([Environment]::GetFolderPath('UserProfile')) '.codex/skill-backups'
    $null = New-Item -ItemType Directory -Path $backupRoot -Force
    $backup = Join-Path $backupRoot ('ss14-gm-client-' + [DateTime]::UtcNow.ToString('yyyyMMddHHmmssfff'))
    Copy-Item -LiteralPath $resolved -Destination $backup -Recurse
}
$null = New-Item -ItemType Directory -Path $resolved -Force
$entry = Join-Path $resolved 'SKILL.md'
Copy-Item -LiteralPath (Join-Path $source 'SKILL.md') -Destination $entry -Force
(Get-Content -LiteralPath $entry -Raw).Replace('__GM_BRIDGE_ROOT__', $PSScriptRoot.Replace('\', '/')) | Set-Content -LiteralPath $entry -Encoding utf8
$oldReferences = Join-Path $resolved 'references'
if (Test-Path -LiteralPath $oldReferences) {
    $expected = [IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath('UserProfile')) '.codex/skills/ss14-gm-client/references'))
    if ([IO.Path]::GetFullPath($oldReferences) -ne $expected) { throw 'Unexpected installed reference path.' }
    Remove-Item -LiteralPath $oldReferences -Recurse -Force
}
[pscustomobject]@{ name = 'ss14-gm-client'; path = $resolved; entry = $entry }
