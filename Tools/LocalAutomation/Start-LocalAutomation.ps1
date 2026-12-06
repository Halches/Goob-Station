[CmdletBinding()]
param(
    [ValidateRange(1024, 65535)] [int] $Port = 12213,
    [switch] $Build,
    [switch] $Headless,
    [switch] $Verify
)

$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
if (!$PSBoundParameters.ContainsKey('Port') -and (Test-Path -LiteralPath (Join-Path $repo 'local-profile.json'))) {
    $Port = (Get-Content -LiteralPath (Join-Path $repo 'local-profile.json') -Raw | ConvertFrom-Json).port
}
& (Join-Path $PSScriptRoot 'Test-LocalPolicy.ps1')
$invoke = Join-Path $PSScriptRoot 'Invoke-LocalAutomation.ps1'
$dotnet = (Get-Command dotnet -CommandType Application).Source
$server = $null
$client = $null
$serverStatus = $null
$clientStatus = $null
$previousPort = $env:SS14_AUTOMATION_PORT

Push-Location -LiteralPath $repo
try {
    if ($Build) {
        foreach ($project in @('Content.Server', 'Content.Goobstation.Server', 'Content.Client', 'Content.Goobstation.Client')) {
            & $dotnet build $project -c Release -m:1 -nodeReuse:false -p:UseSharedCompilation=false -v:q
            if ($LASTEXITCODE -ne 0) { throw "Build failed for $project." }
        }
    }

    $status = "http://127.0.0.1:$Port/status"
    $alreadyRunning = try { $null = Invoke-RestMethod $status -TimeoutSec 1; $true } catch { $false }
    if ($alreadyRunning) { throw "A server is already running on port $Port." }

    $env:SS14_AUTOMATION_PORT = [string]$Port
    $runDir = Join-Path $repo "bin/LocalAutomation/$Port"
    $null = New-Item -ItemType Directory -Path $runDir -Force
    $serverOutput = Join-Path $runDir 'server.log'
    $clientOutput = Join-Path $runDir 'client.log'
    $serverArgs = @('bin/Content.Server/Content.Server.dll', '--config-file', 'local.toml',
        '--data-dir', "bin/LocalAutomation/$Port/server-data", '--cvar', 'net.bindto=127.0.0.1',
        '--cvar', "net.port=$Port", '--cvar', 'net.upnp=false', '--cvar', 'hub.advertise=false')
    $server = Start-Process $dotnet -ArgumentList $serverArgs -WorkingDirectory $repo -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $serverOutput -RedirectStandardError "$serverOutput.err"

    $stopwatch = [Diagnostics.Stopwatch]::StartNew()
    do {
        if ($server.HasExited) { throw "Server exited. See $serverOutput and $serverOutput.err." }
        if (Select-String -LiteralPath $serverOutput -Pattern '-> Ready' -SimpleMatch -Quiet) {
            try { $serverStatus = & $invoke -Role server -Port $Port -ConnectTimeoutMs 500 -Request @{ op = 'status' } }
            catch { Write-Verbose $_ }
        }
        if (!$serverStatus) { Start-Sleep -Milliseconds 300 }
    } until ($serverStatus -or $stopwatch.Elapsed.TotalSeconds -ge 180)
    if (!$serverStatus) { throw "The server automation API did not start. See $serverOutput." }

    # The round already started on Dev. Route new connections through the API's
    # explicit Captain spawn rather than the game's default late-join selection.
    $null = & $invoke -Role server -Port $Port -Request @{ op = 'console'; command = 'cvar game.lobbyenabled true' }

    $clientArgs = @('bin/Content.Client/Content.Client.dll', '--self-contained', '--connect', '--connect-address', "127.0.0.1:$Port", '--username', 'LocalAutomation')
    if ($Headless) { $clientArgs += '--headless' }
    $client = Start-Process $dotnet -ArgumentList $clientArgs -WorkingDirectory $repo -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $clientOutput -RedirectStandardError "$clientOutput.err"

    $stopwatch.Restart()
    do {
        if ($client.HasExited) { throw "Client exited. See $clientOutput and $clientOutput.err." }
        try { $null = & $invoke -Role server -Port $Port -ConnectTimeoutMs 500 -Request @{ op = 'join'; username = 'LocalAutomation' } }
        catch { Write-Verbose $_ }
        try { $clientStatus = & $invoke -Role client -Port $Port -ConnectTimeoutMs 500 -Request @{ op = 'status' } }
        catch { Start-Sleep -Milliseconds 300 }
    } until (($clientStatus.localServer -and $clientStatus.player -and $clientStatus.state -eq 'GameplayState') -or $stopwatch.Elapsed.TotalSeconds -ge 180)
    if (!$clientStatus.localServer -or !$clientStatus.player -or $clientStatus.state -ne 'GameplayState') {
        throw "The client did not enter gameplay. See $clientOutput."
    }

    Write-Host "Goob Station automation is ready on 127.0.0.1:$Port. Character entity: $($clientStatus.player)."
    if ($Verify) {
        & (Join-Path $PSScriptRoot 'Test-LocalAutomation.ps1') -Port $Port -Headless:$Headless
    }
    else {
        $client.WaitForExit()
        if ($client.ExitCode -ne 0) { throw "Client exited with code $($client.ExitCode). See $clientOutput." }
    }
}
finally {
    if ($client -and !$client.HasExited) { $client.Kill(); $client.WaitForExit() }
    if ($server -and !$server.HasExited) {
        try { $null = & $invoke -Role server -Port $Port -ConnectTimeoutMs 1000 -Request @{ op = 'console'; command = 'shutdown' } }
        catch { Write-Verbose $_ }
        if (!$server.WaitForExit(5000)) { $server.Kill(); $server.WaitForExit() }
    }
    $env:SS14_AUTOMATION_PORT = $previousPort
    Pop-Location
}
