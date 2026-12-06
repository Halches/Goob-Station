[CmdletBinding()]
param([Parameter(Mandatory)] [int] $ProcessId, [switch] $Graphical)
$ErrorActionPreference = 'Stop'
$invoke = Join-Path $PSScriptRoot 'Invoke-StationAi.ps1'
$capabilities = & $invoke -ProcessId $ProcessId -Request @{ op = 'capabilities' }
foreach ($operation in @('status','capabilities','control','observe','wait','act','screenshot')) {
    if ($operation -notin $capabilities.operations) { throw "Missing operation: $operation" }
}
$status = & $invoke -ProcessId $ProcessId -Request @{ op = 'status' }
if (!$status.connected -or !$status.actor -or $status.state -ne 'GameplayState') { throw 'Prepare the existing station AI role on an isolated stock server first.' }
$started = & $invoke -ProcessId $ProcessId -Request @{ op = 'control'; action = 'start' }
try {
    $observation = & $invoke -ProcessId $ProcessId -Request @{ op = 'observe' }
    $note = "smoke-$([guid]::NewGuid().ToString('N'))"
    $request = @{ op = 'act'; session = $started.session; snapshot = $observation.snapshot; commandId = [guid]::NewGuid().ToString('N'); kind = 'remember'; text = $note }
    $first = & $invoke -ProcessId $ProcessId -Request $request
    $second = & $invoke -ProcessId $ProcessId -Request $request
    if ($first.commandId -ne $second.commandId) { throw 'Repeated command did not return the same receipt.' }
    $fresh = & $invoke -ProcessId $ProcessId -Request @{ op = 'observe' }
    if (@($fresh.notes | Where-Object { $_.Contains($note) }).Count -ne 1) { throw 'Repeated command duplicated the note.' }
    if ($Graphical) {
        $screen = & $invoke -ProcessId $ProcessId -Request @{ op = 'screenshot' }
        if (!(Test-Path -LiteralPath $screen.path)) { throw 'Screenshot was not saved.' }
    }
    $null = & $invoke -ProcessId $ProcessId -Request @{ op = 'control'; action = 'stop' }
    $rejected = $false
    try { $null = & $invoke -ProcessId $ProcessId -Request $request } catch { $rejected = $true }
    if (!$rejected) { throw 'Stopped session accepted a stale command.' }
    [pscustomobject]@{ passed = $true; actor = $status.actor; sceneObjects = @($fresh.scene).Count; graphical = [bool]$Graphical; checks = @('capabilities','handoff','observe','deduplication','memory','stop','stale-session') }
}
finally { $null = & $invoke -ProcessId $ProcessId -Request @{ op = 'control'; action = 'stop' } }
