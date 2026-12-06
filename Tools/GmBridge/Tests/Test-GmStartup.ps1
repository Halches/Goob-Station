[CmdletBinding()]
param([int] $ServerPort = 12413, [int] $StatusPort = 12417)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
if (!(Test-Path -LiteralPath "$repo/bin/GmTest/$ServerPort/server-process.json")) { throw 'Start the isolated GM test server first.' }
$publicKey = [Convert]::ToBase64String([byte[]]::new(32))
$sessionPath = Join-Path $repo 'bin/GmClient/gm-session.json'
$previousSession = if (Test-Path -LiteralPath $sessionPath) { Get-Content -LiteralPath $sessionPath -Raw } else { $null }
$job = Start-Job -ArgumentList $StatusPort,$ServerPort,$publicKey -ScriptBlock {
    param($StatusPort,$ServerPort,$Key)
    $listener = [Net.HttpListener]::new()
    $listener.Prefixes.Add("http://127.0.0.1:$StatusPort/")
    $listener.Start()
    try {
        $context = $listener.GetContext()
        if ($context.Request.Url.AbsolutePath -ne '/fixture/info') { throw 'Status path prefix was lost.' }
        $body = @{connect_address="udp://127.0.0.1:$ServerPort";auth=@{public_key=$Key};build=@{version='test'}} | ConvertTo-Json -Compress
        $bytes = [Text.Encoding]::UTF8.GetBytes($body)
        $context.Response.ContentType = 'application/json'
        $context.Response.OutputStream.Write($bytes)
        $context.Response.Close()
    }
    finally { $listener.Close() }
}
$launch = $null
try {
    $deadline = [DateTime]::UtcNow.AddSeconds(10)
    while (!(Get-NetTCPConnection -LocalPort $StatusPort -State Listen -ErrorAction SilentlyContinue)) {
        if ([DateTime]::UtcNow -gt $deadline -or $job.State -eq 'Failed') { throw 'Local metadata fixture did not start.' }
        Start-Sleep -Milliseconds 100
    }
    # A nonexistent launcher account checks auth failure without accessing a real user's token.
    $launch = & "$PSScriptRoot/../Start-GmClient.ps1" -ServerAddress "ss14://127.0.0.1:$StatusPort/fixture" -AccountName ('NoSuchGmAccount' + [guid]::NewGuid().ToString('N')) -Headless
    if ($launch.connectAddress -ne "127.0.0.1:$ServerPort" -or !$launch.serverKeyProvided) { throw 'Native metadata address/key was not propagated.' }
    $null = Receive-Job -Job $job -Wait -ErrorAction Stop
    $status = $null
    $deadline = [DateTime]::UtcNow.AddSeconds(60)
    do {
        try { $status = & "$PSScriptRoot/../Invoke-Gm.ps1" -ProcessId $launch.processId -Request @{op='status'} -TimeoutMs 1000 } catch {}
        if ($status.launchFailure) { break }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $deadline)
    if (!$status.launchFailure -or $status.connected) { throw 'Missing launcher authentication did not leave a queryable disconnected process.' }
    [pscustomobject]@{passed=$true;checks=@('status-path-prefix','native-connect-address-and-public-key','auth-failure-before-connect','disconnected-status-endpoint');processId=$launch.processId;launchFailure=$status.launchFailure}
}
finally {
    Stop-Job -Job $job
    Remove-Job -Job $job -Force
    if ($launch) {
        $owned = Get-Process -Id $launch.processId -ErrorAction SilentlyContinue
        if ($owned -and $owned.Path -eq "$repo\bin\GmClient\Content.Client.exe") { Stop-Process -Id $owned.Id }
        $selected = Get-Content -LiteralPath $sessionPath -Raw | ConvertFrom-Json
        if ($selected.processId -eq $launch.processId -and $previousSession) { Set-Content -LiteralPath $sessionPath -Value $previousSession -Encoding utf8 }
    }
}
