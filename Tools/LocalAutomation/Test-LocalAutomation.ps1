[CmdletBinding()]
param([ValidateRange(1024, 65535)] [int] $Port = 12213, [switch] $Headless)

$ErrorActionPreference = 'Stop'
if (!$PSBoundParameters.ContainsKey('Port')) {
    $profilePath = Join-Path $PSScriptRoot '../../local-profile.json'
    if (Test-Path -LiteralPath $profilePath) { $Port = (Get-Content -LiteralPath $profilePath -Raw | ConvertFrom-Json).port }
}
$invoke = Join-Path $PSScriptRoot 'Invoke-LocalAutomation.ps1'

function Wait-ForResult([scriptblock] $Check, [string] $Description) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        $result = & $Check
        if ($result) { return $result }
        Start-Sleep -Milliseconds 100
    } while ($timer.Elapsed.TotalSeconds -lt 10)
    throw "Timed out waiting for $Description."
}

$client = & $invoke -Port $Port -Request @{ op = 'status' }
$server = & $invoke -Port $Port -Role server -Request @{ op = 'status' }
$player = $client.player
if (!$client.localServer -or !$player -or $client.state -ne 'GameplayState' -or $player -notin $server.players.entity) {
    throw 'Client and server disagree on the active player.'
}

$before = & $invoke -Port $Port -Request @{ op = 'entity' }
if ($before.entity -ne $player -or !@($before.containers.PSObject.Properties).Count) {
    throw 'The client could not read the player inventory.'
}
$serverPlayer = & $invoke -Port $Port -Role server -Request @{ op = 'entity'; entity = $player }
if ($serverPlayer.job -ne 'Captain') { throw "The API did not spawn a Captain (actual job: $($serverPlayer.job))." }
Write-Host 'PASS: client entered GameplayState with a Captain confirmed by server state.'

foreach ($peer in @('server', 'client')) {
    $deadlineStatus = & $invoke -Port $Port -Role $peer -OperationTimeoutMs 15000 -Request '{"op":"status"}'
    if ($deadlineStatus.role -ne $peer) { throw "Long-deadline JSON request reached the wrong peer." }
}
Write-Host 'PASS: bounded per-operation deadlines and raw JSON requests work on both API peers.'

foreach ($peer in @('server', 'client')) {
    $capabilities = & $invoke -Port $Port -Role $peer -Request @{ op = 'capabilities' }
    if ($capabilities.apiVersion -ne 2 -or 'prototypes' -notin $capabilities.operations -or 'list' -notin $capabilities.operations) {
        throw "The $peer is missing API v2 capabilities."
    }
    $prototypes = @(& $invoke -Port $Port -Role $peer -Request @{ op = 'prototypes'; filter = 'Multitool' })
    if ('Multitool' -notin $prototypes.id) { throw "The $peer cannot discover the Multitool prototype." }
}
$found = @(& $invoke -Port $Port -Role server -Request @{ op = 'entities'; filter = $before.name; component = 'MindContainerComponent'; map = $before.map })
if ($player -notin $found.entity) { throw 'Entity discovery did not find the controlled player.' }
$members = @(& $invoke -Port $Port -Role server -Request @{ op = 'list'; path = "/entity/$((& $invoke -Port $Port -Role server -Request @{ op = 'entity'; entity = $player }).uid)/Transform" })
if (!$members.Count) { throw 'View Variables member discovery returned no paths.' }

$fixture = & $invoke -Port $Port -Role server -Request @{ op = 'spawn'; entity = $player; prototype = 'Multitool' }
$variablePath = "/entity/$($fixture.uid)/Transform/NoLocalRotation"
$null = & $invoke -Port $Port -Role server -Request @{ op = 'write'; path = $variablePath; value = 'true' }
$readback = & $invoke -Port $Port -Role server -Request @{ op = 'read'; path = $variablePath }
if ($readback -notmatch '(?i)true') { throw 'View Variables write/read did not round-trip.' }
$moved = & $invoke -Port $Port -Role server -Request @{ op = 'teleport'; entity = $fixture.entity; target = $player }
if ([Math]::Abs($moved.x - $before.x) -gt 0.1 -or [Math]::Abs($moved.y - $before.y) -gt 0.1) { throw 'Scene teleport failed.' }
$null = & $invoke -Port $Port -Role server -Request @{ op = 'invoke'; path = "/entity/$($fixture.uid)/QueueDelete" }
$null = Wait-ForResult {
    $remaining = @(& $invoke -Port $Port -Role server -Request @{ op = 'nearby'; entity = $player; radius = 2; filter = 'Multitool'; limit = 300 })
    $fixture.entity -notin $remaining.entity
} 'VV invocation to delete the disposable fixture'
$fixture = & $invoke -Port $Port -Role server -Request @{ op = 'spawn'; entity = $player; prototype = 'Multitool' }
$null = & $invoke -Port $Port -Role server -Request @{ op = 'delete'; entity = $fixture.entity }
$null = Wait-ForResult {
    $remaining = @(& $invoke -Port $Port -Role server -Request @{ op = 'nearby'; entity = $player; radius = 2; filter = 'Multitool' })
    $fixture.entity -notin $remaining.entity
} 'scene deletion to finish'
Write-Host 'PASS: API v2 discovery, prototypes, scene setup, VV read/write/list/invoke and deletion.'

$prototype = 'Multitool'
$query = @{ op = 'nearby'; entity = $player; filter = $prototype; radius = 2 }
$spawned = & $invoke -Port $Port -Role server -Request @{ op = 'spawn'; prototype = $prototype; entity = $player }
$item = Wait-ForResult {
    & $invoke -Port $Port -Request $query | Where-Object { $_.entity -eq $spawned.entity } | Select-Object -First 1
} 'the spawned item to replicate to the client'

$null = & $invoke -Port $Port -Request @{ op = 'input'; function = 'Use'; entity = $item.entity }
foreach ($peer in @('server', 'client')) {
    $null = Wait-ForResult {
        $state = & $invoke -Port $Port -Role $peer -Request @{ op = 'entity'; entity = $player }
        $item.entity -in @($state.containers.PSObject.Properties | ForEach-Object Value)
    } "$peer to show the spawned item in a hand"
    $heldItem = & $invoke -Port $Port -Role $peer -Request @{ op = 'entity'; entity = $item.entity }
    if ($heldItem.parent -ne $player) { throw "The $peer still shows the item on the floor." }
}
Write-Host 'PASS: client picked up a spawned item; the client and server agree on its container and parent.'

$moved = $false
foreach ($direction in @('MoveRight', 'MoveLeft', 'MoveUp', 'MoveDown')) {
    $origin = & $invoke -Port $Port -Role server -Request @{ op = 'entity'; entity = $player }
    $move = @{ op = 'input'; function = $direction; action = 'down' }
    $null = & $invoke -Port $Port -Request $move
    try {
        $timer = [Diagnostics.Stopwatch]::StartNew()
        do {
            Start-Sleep -Milliseconds 100
            $after = & $invoke -Port $Port -Role server -Request @{ op = 'entity'; entity = $player }
            $distance = [Math]::Sqrt([Math]::Pow($after.x - $origin.x, 2) + [Math]::Pow($after.y - $origin.y, 2))
            $moved = $distance -gt 0.15
        } until ($moved -or $timer.Elapsed.TotalSeconds -ge 3)
    }
    finally {
        $move.action = 'up'
        $null = & $invoke -Port $Port -Request $move
    }
    if ($moved) { break }
}
if (!$moved) { throw "Normal movement failed in four directions at map $($after.map), position $($after.x),$($after.y)." }
Write-Host 'PASS: game input moved the player on the server.'

if (!$Headless) {
    $menuBinding = & $invoke -Port $Port -Request @{ op = 'bindings' } |
        Where-Object function -eq 'ShowEscapeMenu' | Select-Object -First 1
    if (!$menuBinding) { throw 'No binding is registered for the escape menu.' }
    $null = & $invoke -Port $Port -Request @{ op = 'key'; key = $menuBinding.key }
    $button = Wait-ForResult {
        & $invoke -Port $Port -Request @{ op = 'ui'; filter = 'OptionsButton' } |
            Where-Object { $_.name -eq 'OptionsButton' -and $_.width -gt 0 -and $_.height -gt 0 } | Select-Object -First 1
    } 'the Options button to become visible'
    $null = & $invoke -Port $Port -Request @{ op = 'click'; id = $button.id }
    $null = Wait-ForResult {
        & $invoke -Port $Port -Request @{ op = 'ui'; filter = 'OptionsMenu' } | Where-Object type -eq 'OptionsMenu'
    } 'the Options window to open after clicking its button'
    Write-Host 'PASS: found and clicked the Options button using the UI tree.'
}

& (Join-Path $PSScriptRoot 'Test-PrototypeUpload.ps1') -Port $Port
& (Join-Path $PSScriptRoot 'Test-ClientPeers.ps1') -Port $Port

$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$report = @{
    success = $true
    verifiedAtUtc = [DateTime]::UtcNow.ToString('o')
    apiVersion = 2
    port = $Port
    graphicalUiVerified = !$Headless
    gameCommit = (& git -C $repo rev-parse HEAD)
    submodules = @(& git -C $repo submodule status --recursive)
    client = (& $invoke -Port $Port -Request @{ op = 'status' })
    player = (& $invoke -Port $Port -Role server -Request @{ op = 'entity'; entity = $player })
    apiFiles = @(Get-ChildItem -LiteralPath $PSScriptRoot -Recurse -File |
        Where-Object { $_.Extension -in @('.cs', '.ps1') } |
        Sort-Object FullName | ForEach-Object {
            @{ path = [IO.Path]::GetRelativePath($repo, $_.FullName); sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash }
        })
}
$reportPath = Join-Path $repo "bin/LocalAutomation/$Port/verification.json"
[IO.File]::WriteAllText($reportPath, (ConvertTo-Json $report -Depth 12), [Text.UTF8Encoding]::new($false))
Write-Host "PASS: verification report saved to $reportPath"
