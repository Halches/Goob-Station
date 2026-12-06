[CmdletBinding(DefaultParameterSetName = 'Object')]
param(
    [Parameter(Mandatory)] [ValidateRange(1, 2147483647)] [int] $ProcessId,
    [Parameter(Mandatory, ParameterSetName = 'Object')] [hashtable] $Request,
    [Parameter(Mandatory, ParameterSetName = 'File')] [string] $RequestFile,
    [switch] $Wait,
    [ValidateRange(100, 300000)] [int] $TimeoutMs = 25000
)
$ErrorActionPreference = 'Stop'
if ($PSCmdlet.ParameterSetName -eq 'File') {
    $Request = Get-Content -LiteralPath $RequestFile -Raw | ConvertFrom-Json -AsHashtable
}
function Send-GmRequest([hashtable] $Body) {
    $pipe = [IO.Pipes.NamedPipeClientStream]::new('.', "SS14.Gm.$ProcessId", [IO.Pipes.PipeDirection]::InOut, [IO.Pipes.PipeOptions]::Asynchronous)
    try {
        $pipe.Connect([Math]::Min($TimeoutMs, 10000))
        $encoding = [Text.UTF8Encoding]::new($false)
        $writer = [IO.StreamWriter]::new($pipe, $encoding, 4096, $true)
        $reader = [IO.StreamReader]::new($pipe, $encoding, $false, 4096, $true)
        try {
            $writer.WriteLine(($Body | ConvertTo-Json -Depth 64 -Compress))
            $writer.Flush()
            $line = $reader.ReadLineAsync().WaitAsync([TimeSpan]::FromMilliseconds($TimeoutMs)).GetAwaiter().GetResult()
            if (!$line) { throw 'GM client closed its pipe without a reply. Do not automatically repeat a mutation.' }
            $reply = $line | ConvertFrom-Json -Depth 64
            if (!$reply.ok) { throw "GM API: $($reply.error)" }
            return $reply.result
        }
        finally { $reader.Dispose(); $writer.Dispose() }
    }
    finally { $pipe.Dispose() }
}
$mutations = @('console', 'vv.write', 'vv.writeMany', 'vv.invoke', 'vv.modify', 'placement', 'ui.act', 'input', 'files.reply', 'prototype.load', 'resources.upload', 'connection')
if ($Request.op -in $mutations) {
    if (!$Request.session) { throw 'Explicit session is required for a mutation. Use the token from the observation that selected its targets; after a context change, select them again.' }
    if (!$Request.operationId) { $Request.operationId = [guid]::NewGuid().ToString('N') }
}
try {
    $result = Send-GmRequest $Request
    if ($Wait -and $Request.op -in $mutations) {
        $deadline = [DateTime]::UtcNow.AddMilliseconds($TimeoutMs)
        while ($result.status -in @('pending', 'running') -and [DateTime]::UtcNow -lt $deadline) {
            Start-Sleep -Milliseconds 80
            $result = Send-GmRequest @{ op = 'operation'; operationId = $Request.operationId }
        }
    }
    $result
}
catch {
    if ($Request.op -in $mutations) {
        throw "GM operationId=$($Request.operationId), session=$($Request.session): result was not confirmed. Query this operation before issuing another change. $($_.Exception.Message)"
    }
    throw
}
