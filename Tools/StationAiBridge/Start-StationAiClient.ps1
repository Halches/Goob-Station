[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $ServerAddress,
    [string] $AccountName,
    [switch] $Offline,
    [string] $Username = 'StationAiPilot',
    [switch] $Headless
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
if ($ServerAddress -match '[\s"\r\n]' -or $ServerAddress.StartsWith('+')) { throw 'Use a server host:port without whitespace or quotes.' }
if (!$Offline -and $AccountName -notmatch '^[A-Za-z0-9_.-]+$') { throw 'Specify -AccountName for an existing login in the normal SS14 launcher.' }
if ($Offline -and $Username -notmatch '^[A-Za-z0-9_.-]+$') { throw 'Offline username contains unsupported characters.' }
$executable = Join-Path $repo 'bin/Content.Client/Content.Client.exe'
$existing = @(Get-Process -Name 'Content.Client' -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $executable })
if ($existing.Count -gt 1) { throw 'Several ordinary event clients are running. Select the intended PID explicitly via Invoke-StationAi.ps1.' }
if ($existing.Count -eq 1) {
    [pscustomobject]@{
        processId = $existing[0].Id
        pipe = "SS14.StationAi.$($existing[0].Id)"
        server = $null
        requestedServer = $ServerAddress
        client = $executable
        reused = $true
        ready = $false
        message = 'Reusing the ordinary event client. Check its actual server and station AI status before acting.'
    }
    return
}

# Build the one ordinary event client with launcher authentication support.
Push-Location -LiteralPath $repo
try {
    $projects = @('Content.Client')
    if (Test-Path -LiteralPath 'Content.Goobstation.Client/Content.Goobstation.Client.csproj') { $projects += 'Content.Goobstation.Client' }
    foreach ($project in $projects) {
        & dotnet build $project -c Release -m:1 -nodeReuse:false -p:UseSharedCompilation=false -p:RobustToolsBuild=true -v:q
        if ($LASTEXITCODE -ne 0) { throw "Event client build failed: $project" }
    }
}
finally { Pop-Location }

if (!(Test-Path -LiteralPath $executable)) { throw 'The ordinary event client is missing after build.' }
$start = [Diagnostics.ProcessStartInfo]::new($executable)
$start.WorkingDirectory = $repo
$start.UseShellExecute = $false
$start.CreateNoWindow = [bool]$Headless
$start.WindowStyle = if ($Headless) { [Diagnostics.ProcessWindowStyle]::Hidden } else { [Diagnostics.ProcessWindowStyle]::Normal }
$null = $start.Environment.Remove('SS14_STATION_AI')
$null = $start.Environment.Remove('SS14_GM_BRIDGE')
$null = $start.Environment.Remove('SS14_AUTOMATION_PORT')
$null = $start.Environment.Remove('ROBUST_AUTH_TOKEN')
$null = $start.Environment.Remove('ROBUST_AUTH_USERID')
$null = $start.Environment.Remove('ROBUST_AUTH_PUBKEY')
$start.ArgumentList.Add('--self-contained')
if ($Headless) { $start.ArgumentList.Add('--headless') }
if ($Offline) {
    $start.ArgumentList.Add('--username')
    $start.ArgumentList.Add($Username)
}
else { $start.ArgumentList.Add("+launchauth $AccountName") }
$start.ArgumentList.Add('--connect')
$start.ArgumentList.Add('--connect-address')
$start.ArgumentList.Add($ServerAddress)
$client = [Diagnostics.Process]::Start($start)
[pscustomobject]@{
    processId = $client.Id
    pipe = "SS14.StationAi.$($client.Id)"
    server = $ServerAddress
    client = $executable
    ready = $false
    message = 'Wait for connection, occupy the station AI role normally, then hand over control.'
}
