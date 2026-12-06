[CmdletBinding()]
param([int]$Port=12213,[switch]$KeepRunning)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$invoke=Join-Path $PSScriptRoot 'Invoke-LocalAutomation.ps1'
$primary=& $invoke -Port $Port -Request @{op='status'}
if(!$primary.localServer -or !$primary.player){throw 'A ready loopback client is required.'}
$runDir=Join-Path $repo "bin/LocalAutomation/$Port"
$savedPort=$env:SS14_AUTOMATION_PORT
$savedInstance=$env:SS14_AUTOMATION_CLIENT_INSTANCE
$peer=$null
$peerState=$null
$success=$false
try{
    $env:SS14_AUTOMATION_PORT=[string]$Port
    $env:SS14_AUTOMATION_CLIENT_INSTANCE='receiver'
    $args=@('bin/Content.Client/Content.Client.dll','--self-contained','--headless','--connect','--connect-address',"127.0.0.1:$Port",'--username','LocalAutomationReceiver')
    $peer=Start-Process (Get-Command dotnet).Source -ArgumentList $args -WorkingDirectory $repo -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $runDir 'receiver.log') -RedirectStandardError (Join-Path $runDir 'receiver.log.err')
    $clock=[Diagnostics.Stopwatch]::StartNew()
    do{
        if($peer.HasExited){throw 'Receiver client exited.'}
        try{$null=& $invoke -Port $Port -Role server -Request @{op='join';username='LocalAutomationReceiver'}}
        catch{if($_ -notmatch 'not connected'){throw}}
        try{$peerState=& $invoke -Port $Port -ClientInstance receiver -ConnectTimeoutMs 300 -Request @{op='status'}}
        catch [System.Management.Automation.ParameterBindingException]{throw}
        catch{Start-Sleep -Milliseconds 300}
    }until(($peerState.localServer -and $peerState.player -and $peerState.state -eq 'GameplayState') -or $clock.Elapsed.TotalSeconds -ge 90)
    if(!$peerState.localServer -or !$peerState.player -or $peerState.player -eq $primary.player){throw 'Clients are not independently addressable.'}
    $null=& $invoke -Port $Port -Role server -Request @{op='teleport';entity=$peerState.player;target=$primary.player}
    $token='APIChatProbe'+[Guid]::NewGuid().ToString('N')
    $null=& $invoke -Port $Port -Request @{op='console';command="say `"$token`""}
    $clock.Restart()
    do{
        $messages=@(& $invoke -Port $Port -ClientInstance receiver -Request @{op='chat';filter=$token})
        if(!$messages.Count){Start-Sleep -Milliseconds 100}
    }until($messages.Count -or $clock.Elapsed.TotalSeconds -ge 6)
    if(!$messages.Count -or $primary.player -notin $messages.sender){throw 'Receiver did not receive the native spoken message.'}
    $reply=$token+'Reply'
    $null=& $invoke -Port $Port -ClientInstance receiver -Request @{op='console';command="say `"$reply`""}
    $clock.Restart()
    do{
        $messages=@(& $invoke -Port $Port -Request @{op='chat';filter=$reply})
        if(!$messages.Count){Start-Sleep -Milliseconds 100}
    }until($messages.Count -or $clock.Elapsed.TotalSeconds -ge 6)
    if(!$messages.Count -or $peerState.player -notin $messages.sender){throw 'Primary did not receive the native reply.'}
    $success=$true
    Write-Host 'PASS: two independent loopback clients exchanged native chat messages; histories preserve sender identities.'
    if($KeepRunning){
        @{pid=$peer.Id;player=$peerState.player;port=$Port;instance='receiver';verifiedAtUtc=[DateTime]::UtcNow.ToString('o')}|ConvertTo-Json|Set-Content -LiteralPath (Join-Path $runDir 'receiver-session.json') -Encoding utf8
    }
}finally{
    $env:SS14_AUTOMATION_PORT=$savedPort
    $env:SS14_AUTOMATION_CLIENT_INSTANCE=$savedInstance
    if(!$KeepRunning -or !$success){
        if($peer -and !$peer.HasExited){$peer.Kill();$peer.WaitForExit()}
        if($peerState.player){$null=& $invoke -Port $Port -Role server -Request @{op='delete';entity=$peerState.player}}
    }
}
