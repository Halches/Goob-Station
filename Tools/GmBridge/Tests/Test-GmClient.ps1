[CmdletBinding()]
param([Parameter(Mandatory)] [int] $ProcessId, [switch] $Graphical, [int] $ServerPort = 12413)
$ErrorActionPreference = 'Stop'
$invoke = Join-Path $PSScriptRoot '../Invoke-Gm.ps1'
function Call([hashtable] $Request, [switch] $Wait) {
    if ($Request.op -in @('console','ui.act','input','files.reply','prototype.load') -and !$Request.session) { $Request.session = $script:testSession }
    & $invoke -ProcessId $ProcessId -Request $Request -Wait:$Wait
}
function Await([scriptblock] $Condition, [string] $Failure, [int] $Seconds = 20) {
    $deadline = [DateTime]::UtcNow.AddSeconds($Seconds)
    do { $value = & $Condition; if ($value) { return $value }; Start-Sleep -Milliseconds 100 } while ([DateTime]::UtcNow -lt $deadline)
    throw $Failure
}
$checks = [Collections.Generic.List[string]]::new()
$status = Await { try { $s = Call @{ op = 'status' }; if ($s.connected -and $s.permitted -and $s.actor) { $s } } catch {} } 'Client did not acquire its native test admin rights and attached entity.' 60
if ($status.server -ne "127.0.0.1:$ServerPort" -or !(Test-Path -LiteralPath (Join-Path $PSScriptRoot "../../../bin/GmTest/$ServerPort/server-process.json"))) { throw 'Smoke tests require the isolated GM test server endpoint.' }
$script:testSession = $status.session
$caps = Call @{ op = 'capabilities' }
foreach ($operation in @('commands','console','vv.open','vv.read','vv.write','ui','ui.act','input','prototype.load','resources.upload','files','files.reply','wait','operation')) {
    if ($operation -notin $caps.operations) { throw "Missing generic API channel: $operation" }
}
$checks.Add('runtime-capabilities')
$commands = @(Call @{ op = 'commands'; limit = 3000 })
if ($commands.Count -lt 100) { throw 'Runtime command discovery returned an unexpectedly small catalogue.' }
$checks.Add('dynamic-command-catalogue')
$marker = 'gm-smoke-' + [guid]::NewGuid().ToString('N')
$cursor = (Call @{ op = 'status' }).cursor
$receipt = Call @{ op = 'console'; remote = $true; command = "val string `"$marker`"" } -Wait
if ($receipt.status -ne 'dispatched') { throw 'Native command was not dispatched.' }
$null = Await { (Call @{ op = 'wait'; after = $cursor; timeoutMs = 0 }).events | Where-Object { $_.kind -eq 'console' -and $_.data.text.Contains($marker) -and !$_.data.local } } 'No native server console reply observed.'
$checks.Add('native-console-roundtrip')
$vv = Call @{ op = 'vv.open'; entity = $status.actor }
if (!$vv.handle) { throw 'Remote VV session did not open.' }
$members = @(Call @{ op = 'vv.data'; handle = $vv.handle; kind = 'components' })
if (!$members) { throw 'Remote VV metadata/members were not returned.' }
$null = Call @{ op = 'vv.close'; handle = $vv.handle }
$checks.Add('remote-vv-session')
$status = Call @{ op = 'status' }
$entity = Call @{ op = 'entity'; entity = $status.actor }
if (!$entity.components) { throw 'Transmitted entity inspection failed.' }
$checks.Add('native-attached-entity-inspection')
$testId = 'GmBridgeSmoke' + [guid]::NewGuid().ToString('N')
$file = Join-Path ([IO.Path]::GetTempPath()) "$testId.yml"
@"
- type: entity
  id: $testId
  parent: Crowbar
  name: GM bridge verification
"@ | Set-Content -LiteralPath $file -Encoding utf8
try {
    $null = Call @{ op = 'console'; command = 'loadprototype' } -Wait
    $dialog = Await { @(Call @{ op = 'files' }) | Select-Object -First 1 } 'Native prototype file dialog was not exposed.'
    $null = Call @{ op = 'files.reply'; id = $dialog.id; path = $file } -Wait
    $null = Await { @(Call @{ op = 'prototypes'; filter = $testId }) | Where-Object id -eq $testId } 'Uploaded prototype was not rebroadcast by the stock server.'
    $checks.Add('native-file-dialog-and-prototype-upload')
}
finally { Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue }
$requestId = [guid]::NewGuid().ToString('N')
$request = @{ op = 'console'; session = (Call @{ op = 'status' }).session; operationId = $requestId; remote = $true; command = "self spawn:on $testId" }
$before = @( (Call @{ op = 'entities'; filter = $testId; limit = 2000 }).items )
$first = Call $request -Wait
$second = Call $request -Wait
if ($first.id -ne $second.id) { throw 'Repeated operation returned another identity.' }
$spawned = Await { $items = @((Call @{ op = 'entities'; filter = $testId; limit = 2000 }).items); if ($items.Count -eq $before.Count + 1) { $items } } 'Native Toolshed spawn did not create exactly one entity.'
$checks.Add('toolshed-and-no-duplicate-mutation')
if ($Graphical) {
    $ui = Call @{ op = 'ui' }
    if (!$ui.snapshot -or !$ui.controls) { throw 'No all-root UI snapshot.' }
    $shot = Call @{ op = 'screenshot' }
    if (!(Test-Path -LiteralPath $shot.path)) { throw 'Native client screenshot was not saved.' }
    $checks.Add('all-root-ui-and-native-screenshot')
}
$previous = (Call @{ op = 'status' }).session
$null = Call @{ op = 'control'; action = 'pause' }
$rejected = $false
try { $null = Call @{ op = 'console'; session = $previous; operationId = [guid]::NewGuid().ToString('N'); command = 'echo stale' } } catch { $rejected = $true }
if (!$rejected) { throw 'Paused control accepted a mutation.' }
$null = Call @{ op = 'control'; action = 'resume' }
$checks.Add('pause-and-stale-session')
[pscustomobject]@{ passed = $true; processId = $ProcessId; checks = @($checks); commands = $commands.Count; spawned = $spawned; serverAutomation = $false; graphical = [bool]$Graphical }
