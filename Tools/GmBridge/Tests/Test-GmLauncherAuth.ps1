[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $ClientDirectory,
    [Parameter(Mandatory)] [string] $WorkingDirectory
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
$executable = Join-Path (Resolve-Path -LiteralPath $ClientDirectory).Path 'Content.Client.exe'
$fixture = Join-Path $repo ('bin/GmAuthTests/' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $fixture -Force
$account = 'GmAuthFixture'
# An absolute launcher-data override confines native launchauth to this fake DB.
# No real login/token is read. The nonexistent loopback target cannot accept it.
@'
import sqlite3,sys,uuid
from pathlib import Path
p=Path(sys.argv[1])/'settings.db'
with sqlite3.connect(p) as c:
 c.execute('create table Login(UserId text, UserName text, Token text, Expires text)')
 c.execute('insert into Login values(?,?,?,?)',(str(uuid.uuid4()),sys.argv[2],'NOT-A-REAL-TOKEN','2099-01-01 00:00:00+00:00'))
'@ | python -X utf8 - $fixture $account
if ($LASTEXITCODE -ne 0) { throw 'Fake launcher database creation failed' }
$socket = [Net.Sockets.UdpClient]::new(0)
$port = ([Net.IPEndPoint]$socket.Client.LocalEndPoint).Port
$socket.Dispose()
$owned = $null
try {
    $owned = Start-Process -FilePath $executable -ArgumentList @('--self-contained','--headless',"`"+gmconnect $account 127.0.0.1:$port -`"") -WorkingDirectory $WorkingDirectory -WindowStyle Hidden -PassThru `
        -Environment @{ SS14_GM_BRIDGE='1';SS14_STATION_AI=$null;SS14_AUTOMATION_PORT=$null;SS14_LAUNCHER_APPDATA_NAME=$fixture;ROBUST_AUTH_TOKEN=$null;ROBUST_AUTH_USERID=$null;ROBUST_AUTH_PUBKEY=$null;DOTNET_GCHeapHardLimit='0x60000000' } `
        -RedirectStandardOutput (Join-Path $fixture 'stdout.log') -RedirectStandardError (Join-Path $fixture 'stderr.log')
    $status = $null
    $deadline = [DateTime]::UtcNow.AddSeconds(60)
    do {
        try { $status = & "$PSScriptRoot/../Invoke-Gm.ps1" -ProcessId $owned.Id -Request @{op='status'} -TimeoutMs 1000 } catch { }
        if ($status.launchAccount -or $status.launchFailure) { break }
        Start-Sleep -Milliseconds 200
    } while ([DateTime]::UtcNow -lt $deadline)
    if ($status.launchAccount -ne $account -or $status.launchFailure -or $status.connected) {
        throw "Native fake launcher login failed: account=$($status.launchAccount), failure=$($status.launchFailure), connected=$($status.connected). Logs: $fixture"
    }
    $logged = Select-String -LiteralPath (Join-Path $fixture 'stdout.log') -SimpleMatch "Logged into account $account"
    if (!$logged) { throw 'No native launchauth success evidence' }
    [pscustomobject]@{passed=$true;checks=@('native-launchauth-present','fake-valid-login-read','no-real-credentials','no-server-connected');logs=$fixture}
}
finally {
    if ($owned) {
        $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $($owned.Id)"
        if ($processInfo -and $processInfo.ExecutablePath -eq $executable) { Stop-Process -Id $owned.Id }
    }
}
