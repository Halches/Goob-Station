[CmdletBinding()]
param([int] $ProcessId, [switch] $SnapshotsOnly)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
if(!$ProcessId){$ProcessId=(Get-Content -LiteralPath "$repo/bin/GmClient/gm-session.json" -Raw|ConvertFrom-Json).processId}
$invoke=Join-Path $PSScriptRoot '../Invoke-Gm.ps1'
$status=& $invoke -ProcessId $ProcessId -Request @{op='status'}
if(!$status.connected){throw 'Connect a matching GM client before refreshing runtime snapshots.'}
$commands=@(& $invoke -ProcessId $ProcessId -Request @{op='commands';limit=3000})
$entities=[Collections.Generic.List[string]]::new()
for($offset=0;;$offset+=2000){
    $page=@(& $invoke -ProcessId $ProcessId -Request @{op='prototypes';kind='entity';offset=$offset;limit=2000})
    foreach($prototype in $page){$entities.Add($prototype.id)}
    if($page.Count -lt 2000){break}
}
$after=& $invoke -ProcessId $ProcessId -Request @{op='status'}
if($after.session -ne $status.session){throw 'Context changed during export; keep the previous snapshot and refresh again.'}
$base=(Get-Content -LiteralPath "$repo/bin/GmClient/gm-build.json" -Raw|ConvertFrom-Json).contentBaseCommit
$captured=[DateTime]::UtcNow.ToString('o')
$references=Join-Path $PSScriptRoot '../skill/ss14-gm-client/references'
@{schemaVersion=1;capturedUtc=$captured;server=$status.server;contentBaseCommit=$base;permissionsSnapshot=$true;commands=$commands}|ConvertTo-Json -Depth 8|Set-Content -LiteralPath "$references/commands.snapshot.json" -Encoding utf8
@{schemaVersion=1;capturedUtc=$captured;contentBaseCommit=$base;entityIds=@($entities)}|ConvertTo-Json -Depth 5|Set-Content -LiteralPath "$references/prototypes.snapshot.json" -Encoding utf8
if(!$SnapshotsOnly){
    & python -X utf8 (Join-Path $PSScriptRoot 'build_knowledge.py') build --root $repo
    if($LASTEXITCODE -ne 0){throw 'Knowledge index build failed.'}
}
[pscustomobject]@{commands=$commands.Count;runtimeEntityPrototypes=$entities.Count;contentBaseCommit=$base;database="$repo/bin/GmKnowledge/gm.sqlite3"}
