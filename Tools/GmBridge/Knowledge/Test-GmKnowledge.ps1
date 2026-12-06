[CmdletBinding()]
param([Parameter(Mandatory)] [int] $ProcessId, [int] $ServerPort=12413)
$ErrorActionPreference='Stop'
$invoke=Join-Path $PSScriptRoot '../Invoke-Gm.ps1'
function Read-Gm([hashtable]$request) { & $invoke -ProcessId $ProcessId -Request $request }
function Command([string]$text) {
    $state=Read-Gm @{op='status'}
    if($state.session -ne $script:observed.session -or $state.actor -ne $script:observed.actor){throw 'Context changed; stop test.'}
    $request=@{op='console';session=$script:observed.session;operationId=[guid]::NewGuid().ToString('N');remote=$true;command=$text}
    $result=& $invoke -ProcessId $ProcessId -Request $request -Wait
    if($result.status -ne 'dispatched'){throw "Operation uncertain: $($request.operationId): $($result.error)"}
}
function Await([scriptblock]$condition,[string]$message) {
    $deadline=[DateTime]::UtcNow.AddSeconds(8)
    do { $value=&$condition; if($value){return $value}; Start-Sleep -Milliseconds 80 } while([DateTime]::UtcNow -lt $deadline)
    throw $message
}
$script:observed=Read-Gm @{op='status'}
$repo=(Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
if($script:observed.server -ne "127.0.0.1:$ServerPort" -or !(Test-Path -LiteralPath "$repo/bin/GmTest/$ServerPort/server-process.json")){throw 'Requires the isolated GM test server.'}
$checks=[Collections.Generic.List[string]]::new()
$before=@((Read-Gm @{op='entities';filter='Crowbar';limit=2000}).items | Where-Object prototype -eq Crowbar | ForEach-Object entity)
$handsBefore=@((Read-Gm @{op='ui';filter='SlotButton_body_part_slot'}).controls | Where-Object type -eq HandButton).Count
$fixture=$null
$healthFixture=$null
$powerFixture=$null
try {
    Command 'self spawn:on Crowbar'
    $fixture=Await { $new=@((Read-Gm @{op='entities';filter='Crowbar';limit=2000}).items|Where-Object{$_.prototype -eq 'Crowbar' -and $_.entity -notin $before});if($new.Count -eq 1){$new[0]}elseif($new.Count -gt 1){throw 'Ambiguous spawn; no automatic retry.'} } 'No fixture spawn state confirmation.'
    $checks.Add('spawn.entity')
    $name='GM probe '+[guid]::NewGuid().ToString('N').Substring(0,8)
    Command "rename $($fixture.entity) `"$name`""
    $null=Await { $e=Read-Gm @{op='entity';entity=$fixture.entity};if($e.name -eq $name){$true} } 'Rename did not synchronize.'
    $checks.Add('entity.rename')
    Command "addcomp $($fixture.entity) PointLight"
    $null=Await { $e=Read-Gm @{op='entity';entity=$fixture.entity};if('PointLightComponent' -in $e.components){$true} } 'Component add did not synchronize.'
    $checks.Add('component.add')
    Command "rmcomp $($fixture.entity) PointLight"
    $null=Await { $e=Read-Gm @{op='entity';entity=$fixture.entity};if('PointLightComponent' -notin $e.components){$true} } 'Component remove did not synchronize.'
    $checks.Add('component.remove')
    $cursor=(Read-Gm @{op='status'}).cursor
    Command 'stations:list'
    $null=Await { (Read-Gm @{op='wait';after=$cursor;timeoutMs=0}).events | Where-Object { $_.kind -eq 'console' -and !$_.data.local -and $_.data.text -match 'StandardNanotrasenStation' } } 'Station query had no native station result.'
    $checks.Add('station.inspect')
    $humansBefore=@((Read-Gm @{op='entities';filter='MobHuman';limit=2000}).items|Where-Object prototype -eq MobHuman|ForEach-Object entity)
    Command 'self spawn:on MobHuman'
    $healthFixture=Await { $n=@((Read-Gm @{op='entities';filter='MobHuman';limit=2000}).items|Where-Object{$_.prototype -eq 'MobHuman' -and $_.entity -notin $humansBefore});if($n.Count -eq 1){$n[0]} } 'No unique health fixture.'
    $entityVv=Read-Gm @{op='vv.open';entity=$healthFixture.entity}
    $components=Read-Gm @{op='vv.data';handle=$entityVv.handle;kind='components'}
    $damageType=($components|Where-Object componentName -eq Damageable|Select-Object -First 1).fullName
    if(!$damageType){throw 'Native Damageable component selector was not found.'}
    $null=Read-Gm @{op='vv.close';handle=$entityVv.handle}
    $vv=Read-Gm @{op='vv.open';entity=$healthFixture.entity;component=$damageType}
    function TotalDamage {
        $member=(Read-Gm @{op='vv.data';handle=$vv.handle}).members|Where-Object name -eq TotalDamage|Select-Object -First 1
        $value=$member.value
        if($value.PSObject.Properties['text']){$value=$value.text}
        return [double]::Parse([string]$value,[Globalization.CultureInfo]::InvariantCulture)
    }
    Command "damage Blunt 10 true $($healthFixture.entity)"
    $null=Await { if((TotalDamage) -gt 0){$true} } 'Native damage did not change fixture damage.'
    $checks.Add('body.damage')
    Command "ent $($healthFixture.entity) rep 1 rejuvenate"
    $null=Await { if((TotalDamage) -eq 0){$true} } 'Targeted rejuvenate did not remove fixture damage.'
    $checks.Add('body.heal')
    $null=Read-Gm @{op='vv.close';handle=$vv.handle}
    $cellsBefore=@((Read-Gm @{op='entities';filter='PowerCellHigh';limit=2000}).items|Where-Object prototype -eq PowerCellHigh|ForEach-Object entity)
    Command 'self spawn:on PowerCellHigh'
    $powerFixture=Await { $n=@((Read-Gm @{op='entities';filter='PowerCellHigh';limit=2000}).items|Where-Object{$_.prototype -eq 'PowerCellHigh' -and $_.entity -notin $cellsBefore});if($n.Count -eq 1){$n[0]} } 'No unique power fixture.'
    $entityVv=Read-Gm @{op='vv.open';entity=$powerFixture.entity}
    $components=Read-Gm @{op='vv.data';handle=$entityVv.handle;kind='components'}
    $batteryType=($components|Where-Object componentName -eq Battery|Select-Object -First 1).fullName
    if(!$batteryType){throw 'Native Battery selector was not found.'}
    $null=Read-Gm @{op='vv.close';handle=$entityVv.handle}
    $batteryVv=Read-Gm @{op='vv.open';entity=$powerFixture.entity;component=$batteryType}
    function ChargeRatio {
        $m=(Read-Gm @{op='vv.data';handle=$batteryVv.handle}).members
        $charge=($m|Where-Object name -eq LastCharge|Select-Object -First 1).value
        $maximum=($m|Where-Object name -eq MaxCharge|Select-Object -First 1).value
        return [double]$charge/[double]$maximum
    }
    Command "setbatterypercent $($powerFixture.entity) 50"
    $null=Await {if([Math]::Abs((ChargeRatio)-0.5) -lt 0.001){$true}} 'Battery did not reach 50 percent.'
    Command "setbatterypercent $($powerFixture.entity) 100"
    $null=Await {if([Math]::Abs((ChargeRatio)-1) -lt 0.001){$true}} 'Battery did not reach full charge.'
    $checks.Add('power.battery')
    $null=Read-Gm @{op='vv.close';handle=$batteryVv.handle}
}
finally {
    if($powerFixture){Command "delete $($powerFixture.entity)"}
    if($healthFixture){Command "delete $($healthFixture.entity)"}
    if($fixture){
        Command "delete $($fixture.entity)"
        $null=Await {try{$null=Read-Gm @{op='entity';entity=$fixture.entity}}catch{return $true}} 'Fixture deletion was not observed.'
        $checks.Add('entity.delete')
    }
}
$status=Read-Gm @{op='status'}
$handsAfter=@((Read-Gm @{op='ui';filter='SlotButton_body_part_slot'}).controls|Where-Object type -eq HandButton).Count
if($status.actor -ne $script:observed.actor -or $handsAfter -ne $handsBefore){throw 'User actor/hand state changed during test.'}
$report=[ordered]@{passed=$true;atUtc=[DateTime]::UtcNow.ToString('o');processId=$ProcessId;checks=@($checks);fixture=$fixture.entity;actorUnchanged=$status.actor;handSlotsUnchanged=$handsAfter}
$report|ConvertTo-Json -Depth 5|Set-Content -LiteralPath (Join-Path $status.dataDirectory 'knowledge-live-test.json') -Encoding utf8
[pscustomobject]$report
