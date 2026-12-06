[CmdletBinding()]
param([int] $Port = 12213)

$ErrorActionPreference = 'Stop'
$api = Join-Path $PSScriptRoot 'Invoke-LocalAutomation.ps1'
$status = & $api -Port $Port -Request @{ op = 'status' }
if (!$status.localServer -or $status.state -ne 'GameplayState') {
    throw 'The prototype upload regression requires the local gameplay client.'
}
$id = 'LocalAutomationPrototypeUploadProbeHalch'
$yaml = @"
- type: entity
  parent: Multitool
  id: $id
  name: local prototype upload probe
"@

# Exercise the same native client upload that loadprototype sends after file selection.
$receipt = & $api -Port $Port -Request @{ op = 'prototype.load'; yaml = $yaml }
if (!$receipt.dispatched) { throw 'The native client prototype upload was not dispatched.' }

foreach ($role in @('server', 'client')) {
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    do {
        $found = @(& $api -Port $Port -Role $role -Request @{ op = 'prototypes'; filter = $id })
        if ($id -in $found.id) { break }
        Start-Sleep -Milliseconds 100
    } while ([DateTime]::UtcNow -lt $deadline)
    if ($id -notin $found.id) { throw "The uploaded prototype did not reach the $role." }
}

$spawned = $null
try {
    $spawned = & $api -Port $Port -Role server -Request @{ op = 'spawn'; prototype = $id; entity = $status.player }
    if ($spawned.prototype -ne $id -or $spawned.name -ne 'local prototype upload probe') {
        throw 'The server did not create the uploaded prototype with its uploaded data.'
    }
    Write-Host 'PASS: native client upload reached server and client; the server spawned the uploaded entity.'
}
finally {
    if ($spawned) { $null = & $api -Port $Port -Role server -Request @{ op = 'delete'; entity = $spawned.entity } }
}
