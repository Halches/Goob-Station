[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $ServerAddress,
    [string] $AccountName,
    [switch] $Offline,
    [string] $Username = 'GmAutomation',
    [switch] $Build,
    [switch] $Headless,
    [switch] $Visible
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
if ($ServerAddress -match '[\s"\r\n]' -or $ServerAddress.StartsWith('+')) { throw 'ServerAddress must be a server URI or host:port without whitespace or quotes.' }
if (!$Offline -and $AccountName -notmatch '^[A-Za-z0-9_.-]+$') { throw 'Specify the exact -AccountName already signed into the normal SS14 launcher.' }
if ($Offline -and $Username -notmatch '^[A-Za-z0-9_.-]+$') { throw 'Offline username contains unsupported characters.' }
if ($Build) { $null = & (Join-Path $PSScriptRoot 'Build-GmClient.ps1') }
$directory = Join-Path $repo 'bin/GmClient'
$executable = Join-Path $directory 'Content.Client.exe'
$manifestPath = Join-Path $directory 'gm-build.json'
if (!(Test-Path -LiteralPath $executable) -or !(Test-Path -LiteralPath $manifestPath)) { throw 'Prepared GM client is missing. Run Build-GmClient.ps1 first or use -Build.' }
$manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
$address = $ServerAddress
if ($address -notmatch '^[A-Za-z][A-Za-z0-9+.-]*://') { $address = "ss14://$address" }
$uri = [uri]$address
if ($uri.Scheme -notin @('ss14', 'ss14s')) { throw 'Use ss14:// or ss14s://.' }
. (Join-Path $PSScriptRoot 'Get-GmServerInfoUri.ps1')
$infoUri = Get-GmServerInfoUri -Address $uri
$serverInfo = $null
$compatibility = 'unverified'
try { $serverInfo = Invoke-RestMethod -Uri $infoUri -TimeoutSec 5 } catch { $compatibility = 'status-unavailable' }
if ($serverInfo) {
    $version = [string]$serverInfo.build.version
    $engineVersion = [string]$serverInfo.build.engine_version
    if (!$engineVersion) { $engineVersion = [string]$serverInfo.engine_version }
    if (!$Offline -and $version -match '^[0-9a-f]{7,40}$' -and !$manifest.contentBaseCommit.StartsWith($version, [StringComparison]::OrdinalIgnoreCase)) {
        throw "The server content revision $version differs from the prepared client's $($manifest.contentBaseCommit). Prepare a matching client first."
    }
    $compatibleEngine = if ($manifest.engineBaseCommit) { $manifest.engineBaseCommit } else { $manifest.engineCommit }
    if (!$Offline -and $engineVersion -match '^[0-9a-f]{7,40}$' -and !$compatibleEngine.StartsWith($engineVersion, [StringComparison]::OrdinalIgnoreCase)) {
        throw "The server engine revision $engineVersion differs from the prepared client's base $compatibleEngine. Prepare a matching client first."
    }
    $compatibility = if ($version -match '^[0-9a-f]{7,40}$') { 'content-revision-matched' } else { 'native-handshake-required' }
}
$connectAddress = $uri.Authority
if ($serverInfo.connect_address) {
    $endpoint = [uri]$serverInfo.connect_address
    if (!$endpoint.IsAbsoluteUri -or $endpoint.Scheme -notin @('udp','ss14','ss14s') -or !$endpoint.Host) { throw 'Server /info returned an invalid connect_address.' }
    $connectAddress = $endpoint.Authority
}
$publicKey = if ($serverInfo.auth.public_key) { [string]$serverInfo.auth.public_key } else { '-' }
if ($connectAddress -match '[\s"\r\n]' -or $publicKey -notmatch '^[A-Za-z0-9+/=-]+$') { throw 'Server /info returned invalid connection parameters.' }
$run = Join-Path $directory ('GmBridgeData/launch-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $run -Force
$arguments = [Collections.Generic.List[string]]::new()
$arguments.Add('--self-contained')
if ($Headless) { $arguments.Add('--headless') }
if ($Offline) {
    $arguments.Add('--username'); $arguments.Add($Username)
    $arguments.Add("+gmconnect - $connectAddress $publicKey")
}
else { $arguments.Add("+gmconnect $AccountName $connectAddress $publicKey") }
$childEnvironment = @{ SS14_GM_BRIDGE = '1'; SS14_STATION_AI = $null; SS14_AUTOMATION_PORT = $null;
    ROBUST_AUTH_TOKEN = $null; ROBUST_AUTH_USERID = $null; ROBUST_AUTH_PUBKEY = $null }
$windowStyle = if ($Visible -and !$Headless) { 'Normal' } else { 'Hidden' }
$client = Start-Process -FilePath $executable -ArgumentList @($arguments | ForEach-Object { '"' + $_ + '"' }) -WorkingDirectory $repo -WindowStyle $windowStyle -PassThru -Environment $childEnvironment -RedirectStandardOutput (Join-Path $run 'client.stdout.log') -RedirectStandardError (Join-Path $run 'client.stderr.log')
$launch = [ordered]@{ processId = $client.Id; server = $ServerAddress; connectAddress = $connectAddress; serverKeyProvided = $publicKey -ne '-'; account = $AccountName; offline = [bool]$Offline; launchedUtc = [DateTime]::UtcNow.ToString('o'); logDirectory = $run; compatibility = $compatibility; manifest = $manifestPath }
$launch | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $directory 'gm-session.json') -Encoding utf8
[pscustomobject]$launch
