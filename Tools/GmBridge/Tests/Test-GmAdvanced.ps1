[CmdletBinding()]
param([Parameter(Mandatory)] [int] $ProcessId, [int] $ServerPort = 12413)
$ErrorActionPreference = 'Stop'
$invoke = Join-Path $PSScriptRoot '../Invoke-Gm.ps1'
function Call([hashtable] $Request, [switch] $Wait) {
    if ($Request.op -in @('console','ui.act','input','files.reply','prototype.load','resources.upload','vv.modify','vv.write','connection') -and !$Request.session) { $Request.session = $script:observedSession }
    & $invoke -ProcessId $ProcessId -Request $Request -Wait:$Wait
}
function Await([scriptblock] $Condition, [string] $Failure, [int] $Seconds = 25) {
    $deadline = [DateTime]::UtcNow.AddSeconds($Seconds)
    do { $value = & $Condition; if ($value) { return $value }; Start-Sleep -Milliseconds 150 } while ([DateTime]::UtcNow -lt $deadline)
    throw $Failure
}
function Command([string] $Text) { $r = Call @{op='console';remote=$true;command=$Text} -Wait; if ($r.status -ne 'dispatched') { throw "Command was not dispatched: $Text / $($r.error)" }; return $r }
$status = Call @{op='status'}
$fixture = Join-Path $PSScriptRoot "../../../bin/GmTest/$ServerPort"
if ($status.server -ne "127.0.0.1:$ServerPort" -or !(Test-Path -LiteralPath "$fixture/server-process.json")) { throw 'Advanced tests require the isolated GM test endpoint.' }
if (!$status.permitted -or !$status.actor -or $status.paused) { throw 'Test client needs an active GM and attached actor.' }
$script:observedSession = $status.session
$checks = [Collections.Generic.List[string]]::new()
$proof = [ordered]@{}
$suffix = [guid]::NewGuid().ToString('N')
$mobId = 'GmFixture' + $suffix
$itemId = 'GmItem' + $suffix
$morphId = 'GmMorph' + $suffix
$yaml = @"
- type: entity
  id: $mobId
  parent: MobHuman
- type: entity
  id: $itemId
  parent: Crowbar
- type: polymorph
  id: $morphId
  configuration:
    entity: MobMonkey
    forced: true
    transferName: true
    transferDamage: true
    inventory: Drop
"@
$null = Call @{op='prototype.load';text=$yaml;kind='entity';expectedIds=@($mobId,$itemId)} -Wait
$null = Await { @(Call @{op='prototypes';kind='polymorph';filter=$morphId}) | Where-Object id -eq $morphId } 'Morph prototype was not rebroadcast.'
$null = Command "self spawn:on $mobId"
$mob = Await { (Call @{op='entities';filter=$mobId}).items | Where-Object prototype -eq $mobId } 'Fixture mob did not appear.'
$null = Command "self spawn:on $itemId"
$item = Await { (Call @{op='entities';filter=$itemId}).items | Where-Object prototype -eq $itemId } 'Fixture item did not appear.'
$proof.mob = $mob.entity; $proof.item = $item.entity
$checks.Add('native-spawn-with-state-readback')

$v = Call @{op='vv.open';entity=$item.entity;component='Robust.Shared.GameObjects.MetaDataComponent'}
$m = Call @{op='vv.data';handle=$v.handle}
$member = $m.members | Where-Object name -eq _entityDescription
$null = Call @{op='vv.modify';handle=$v.handle;member=$member.index;value=$suffix} -Wait
$null = Await { (Call @{op='vv.data';handle=$v.handle}).members | Where-Object { $_.name -eq '_entityDescription' -and $_.value -eq $suffix } } 'VV field write did not read back.'
$path = "/prototype/polymorph/$morphId/Configuration/Delay"
$null = Call @{op='vv.write';path=$path;value='61'} -Wait
if ((Call @{op='vv.read';path=$path}).Trim() -ne '61') { throw 'VV native path write did not read back.' }
$checks.Add('remote-vv-field-and-native-path-readback')

$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
$relative = "GmBridge/Maps/$suffix.yml"
$null = Call @{op='resources.upload';path=(Join-Path $repo 'Resources/Maps/Shuttles/shittle.yml');relative=$relative} -Wait
Start-Sleep -Milliseconds 500
$map = Get-Random -Minimum 10000 -Maximum 99999
$null = Command "loadgrid $map /Uploaded/$relative"
$save = "gm-advanced-$suffix.yml"
$null = Command "savemap $map $save true"
$saved = Await { Get-Item -LiteralPath "$fixture/data/$save" -ErrorAction SilentlyContinue | Where-Object Length -gt 100 } 'Native server map save did not produce data.'
$proof.serverMapFile = $saved.FullName
if ((Get-Content -LiteralPath $saved.FullName -Raw) -notmatch 'type: MapGrid') { throw 'Saved map does not contain the uploaded grid.' }
$checks.Add('native-resource-upload-grid-load-and-server-map-save')

$original = $status.actor
try {
    $null = Command "controlmob $($mob.entity)"
    $null = Await { $s=Call @{op='status'}; if ($s.actor -eq $mob.entity) { $s } } 'Mind did not transfer to fixture.'
    $null = Command "tp 0 0 $map"
    $null = Await { $e=Call @{op='entity'}; if ($e.map -eq "$map") { $e } } 'Actor did not teleport to uploaded grid map.'
    $null = Command "tpto $($mob.entity) $($item.entity)"
    $null = Await { try { $e=Call @{op='entity';entity=$item.entity}; if ($e.map -eq "$map") { $e } } catch {} } 'Off-PVS item did not teleport between maps.'
    $checks.Add('native-cross-map-teleport')
    $null = Command "self polymorph $morphId"
    $morphed = Await { try { $e=Call @{op='entity'}; if ($e.prototype -eq 'MobMonkey') { $e } } catch {} } 'Controlled actor did not morph.'
    $player = @(Call @{op='players'}) | Where-Object { $_.connected -and $_.entity -eq $morphed.entity }
    if (!$player) { throw 'Morph lost native player control.' }
    $null = Command 'self unpolymorph'
    $null = Await { $s=Call @{op='status'}; if ($s.actor -eq $mob.entity) { $s } } 'Unpolymorph did not restore actor.'
    $proof.morphed = $morphed.entity
    $checks.Add('generated-polymorph-player-control-and-revert')
    $body = Call @{op='entity'}
    $root = Call @{op='entity';entity=$body.containers.body_root_part[0]}
    foreach ($side in @('right','left')) {
        $arm = $root.containers."body_part_slot_$side arm"[0]
        $armState = Call @{op='entity';entity=$arm}
        $hand = $armState.containers."body_part_slot_$side hand"[0]
        # Native upper-arm removal alone leaves hand slots in this build. Remove the hand while it still belongs to the body, then attach it to the detached arm.
        $null = Command "rmbodypart $hand"
        $null = Command "rmbodypart $arm"
        $symmetry = (Get-Culture).TextInfo.ToTitleCase($side)
        $null = Command "addbodypart $hand $arm `"$side hand`" Hand $symmetry"
    }
    $null = Await { $r=Call @{op='entity';entity=$root.entity}; if (!$r.containers.'body_part_slot_right arm' -and !$r.containers.'body_part_slot_left arm') { $r } } 'Arms remained attached.'
    $null = Await { $u=Call @{op='ui';filter='SlotButton_body_part_slot'}; if (!($u.controls | Where-Object type -eq HandButton)) { 'no hand slots' } } 'Detached hands left usable hand slots.'
    $checks.Add('both-arms-detached-and-hand-slots-removed')
}
finally { $null = Command "controlmob $original" }

$u = Call @{op='ui'}
$later = $u.controls | Where-Object name -eq DismissButton | Select-Object -First 1
if ($later) { $null = Call @{op='ui.act';snapshot=$u.snapshot;id=$later.id;action='click'} -Wait }
$u = Call @{op='ui'}
$admin = $u.controls | Where-Object name -eq AdminButton | Select-Object -First 1
$null = Call @{op='ui.act';snapshot=$u.snapshot;id=$admin.id;action='click'} -Wait
$u = Await { $r=Call @{op='ui'}; if ($r.controls | Where-Object { $_.type -eq 'CommandButton' -and $_.text -eq 'Сделать объявление' }) { $r } } 'Native GM menu did not open.'
$announce = $u.controls | Where-Object { $_.type -eq 'CommandButton' -and $_.text -eq 'Сделать объявление' } | Select-Object -First 1
$null = Call @{op='ui.act';snapshot=$u.snapshot;id=$announce.id;action='click'} -Wait
$u = Await { $r=Call @{op='ui'}; if ($r.controls | Where-Object name -eq Announcer) { $r } } 'Native announcement panel did not open.'
$field = $u.controls | Where-Object name -eq Announcer | Select-Object -First 1
$edited = Call @{op='ui.act';snapshot=$u.snapshot;id=$field.id;action='setText';text='GM fixture'} -Wait
if ($edited.status -ne 'verified' -or $edited.result.text -ne 'GM fixture') { throw 'Native LineEdit did not accept expected text.' }
$u = Call @{op='ui'}
$field = $u.controls | Where-Object name -eq Announcement | Select-Object -First 1
$null = Call @{op='ui.act';snapshot=$u.snapshot;id=$field.id;action='focus'} -Wait
$null = Call @{op='input';kind='text';text=$suffix} -Wait
$u = Await { $r=Call @{op='ui'}; if ($r.controls | Where-Object { $_.name -eq 'Announcement' -and $_.text.Contains($suffix) }) { $r } } 'Native multi-line input did not read back.'
$close = $u.controls | Where-Object name -eq CloseButton | Select-Object -Last 1
$null = Call @{op='ui.act';snapshot=$u.snapshot;id=$close.id;action='click'} -Wait
$checks.Add('gm-panels-native-pointer-lineedit-and-multiline-input')

$ui = Call @{op='ui'}
$dismiss = $ui.controls | Where-Object name -eq DismissButton | Select-Object -First 1
if ($dismiss) {
    $null = Call @{op='ui.act';snapshot=$ui.snapshot;id=$dismiss.id;action='click'} -Wait
    $ui = Call @{op='ui'}
}
$oldVv = Call @{op='vv.open';entity=$original}
$oldSession = $script:observedSession
$null = Call @{op='control';action='pause'}
$null = Call @{op='control';action='resume'}
$script:observedSession = (Call @{op='status'}).session
$rejected = $false
try { $null = Call @{op='vv.data';handle=$oldVv.handle;kind='components'} } catch { $rejected=$true }
if (!$rejected) { throw 'VV handle survived pause/resume.' }
$button = $ui.controls | Where-Object name -eq AdminButton | Select-Object -First 1
$stale = Call @{op='ui.act';snapshot=$ui.snapshot;id=$button.id;action='click'} -Wait
if ($stale.status -ne 'failed') { throw 'UI snapshot survived pause/resume.' }
$checks.Add('pause-invalidates-ui-and-vv-handles')

$beforeRights = $script:observedSession
$null = Command 'deadmin'
$inactive = Await { $s=Call @{op='status'}; if (!$s.permitted -and $s.session -ne $beforeRights) { $s } } 'Native deadmin did not invalidate rights context.'
$rejected = $false
try { $null = Call @{op='console';session=$beforeRights;command='loadprototype'} -Wait } catch { $rejected=$true }
if (!$rejected) { throw 'Old rights session accepted an operation.' }
$script:observedSession = $inactive.session
try {
    $denied = Call @{op='console';command='loadprototype'} -Wait
    if ($denied.status -ne 'denied') { throw 'Native command permission check did not reject inactive GM.' }
}
catch { if ($_.Exception.Message -notmatch 'permissions are unavailable') { throw } }
finally { $null = Call @{op='console';command='readmin'} -Wait }
$active = Await { $s=Call @{op='status'}; if ($s.admin.active -and $s.session -ne $inactive.session) { $s } } 'Native readmin did not restore rights.'
$script:observedSession = $active.session
$checks.Add('native-rights-loss-stale-session-and-command-denial')

$kept = Command ('val string "receipt-survives-' + $suffix + '"')
$null = Call @{op='control';action='pause'}
$script:observedSession = (Call @{op='status'}).session
$null = Call @{op='connection';action='disconnect'} -Wait
$disconnected = Await { $s=Call @{op='status'}; if (!$s.connected) { $s } } 'Process endpoint disappeared on disconnect.'
if (!$disconnected.paused -or (Call @{op='operation';operationId=$kept.id}).id -ne $kept.id) { throw 'Disconnect lost pause or receipt.' }
$script:observedSession = $disconnected.session
$null = Call @{op='connection';action='connect';account='-';server="127.0.0.1:$ServerPort"} -Wait
$reconnected = Await { $s=Call @{op='status'}; if ($s.connected -and $s.permitted) { $s } } 'Same-PID reconnect did not finish.'
if (!$reconnected.paused -or (Call @{op='operation';operationId=$kept.id}).id -ne $kept.id) { throw 'Reconnect lost pause or receipt.' }
$null = Call @{op='control';action='resume'}
$proof.keptReceipt = $kept.id
$checks.Add('same-process-reconnect-retains-receipts-and-pause')
[pscustomobject]@{passed=$true;processId=$ProcessId;checks=@($checks);proof=$proof;serverAutomation=$false}
