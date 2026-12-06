[CmdletBinding()]
param([int] $Port = 12413, [string] $ServerRepository)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../..')).Path
if (!$ServerRepository) { $ServerRepository = $repo }
$directory = Join-Path $repo "bin/GmTest/$Port"
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { throw "Test port $Port is already in use." }
$null = New-Item -ItemType Directory -Path $directory -Force
$config = Join-Path $directory 'server.toml'
@"
[net]
bindto = "127.0.0.1"
port = $Port
upnp = false
[auth]
mode = 0
[game]
hostname = "GM Bridge isolated verification"
map = "Dev"
lobbyenabled = false
map_rotation = false
role_timers = false
[hub]
advertise = false
[console]
loginlocal = true
[shuttle]
arrivals = false
"@ | Set-Content -LiteralPath $config -Encoding utf8
$assembly = Join-Path $ServerRepository 'bin/Content.Server/Content.Server.dll'
if (!(Test-Path -LiteralPath $assembly)) { throw 'Matching prebuilt test server is missing.' }
$arguments = @($assembly, '--config-file', $config, '--data-dir', (Join-Path $directory 'data')) | ForEach-Object { '"' + $_ + '"' }
$server = Start-Process -FilePath 'dotnet' -ArgumentList $arguments -WorkingDirectory $ServerRepository -WindowStyle Hidden -PassThru `
    -Environment @{ SS14_AUTOMATION_PORT = $null; SS14_GM_BRIDGE = $null; SS14_STATION_AI = $null } `
    -RedirectStandardOutput (Join-Path $directory 'server.log') -RedirectStandardError (Join-Path $directory 'server.err.log')
$result = [ordered]@{ processId = $server.Id; port = $Port; directory = $directory; serverAutomation = $false; repository = $ServerRepository }
$result | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $directory 'server-process.json') -Encoding utf8
$deadline = [DateTime]::UtcNow.AddSeconds(60)
while ([DateTime]::UtcNow -lt $deadline) {
    if ($server.HasExited) { throw "Test server exited. Read $directory/server.err.log and server.log." }
    try { $status = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/status" -TimeoutSec 1; if ($status) { [pscustomobject]$result; return } } catch { }
    Start-Sleep -Milliseconds 200
}
throw "Test server did not become ready in 60 seconds. Logs: $directory"
