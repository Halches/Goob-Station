[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$engine = Join-Path $PSScriptRoot '../../RobustToolbox'
$patch = Join-Path $PSScriptRoot 'EngineHooks/file-dialog.patch'
& git -C $engine apply --reverse --check $patch 2>$null
if ($LASTEXITCODE -eq 0) { return }
& git -C $engine apply --check $patch
if ($LASTEXITCODE -ne 0) { throw 'Native file-dialog hook does not match this engine revision. Rebase the small EngineHooks/file-dialog.patch before building.' }
& git -C $engine apply $patch
if ($LASTEXITCODE -ne 0) { throw 'Could not apply the native file-dialog hook.' }
