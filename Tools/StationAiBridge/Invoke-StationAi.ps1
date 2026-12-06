[CmdletBinding()]
param(
    [Parameter(Mandatory)] [int] $ProcessId,
    [Parameter(Mandatory)] [hashtable] $Request,
    [ValidateRange(1000, 35000)] [int] $TimeoutMs = 30000
)
$ErrorActionPreference = 'Stop'
$pipe = [IO.Pipes.NamedPipeClientStream]::new('.', "SS14.StationAi.$ProcessId", [IO.Pipes.PipeDirection]::InOut, [IO.Pipes.PipeOptions]::Asynchronous)
try {
    $pipe.Connect(3000)
    $pipe.ReadMode = [IO.Pipes.PipeTransmissionMode]::Byte
    $reader = [IO.StreamReader]::new($pipe, [Text.UTF8Encoding]::new($false), $false, 4096, $true)
    $writer = [IO.StreamWriter]::new($pipe, [Text.UTF8Encoding]::new($false), 4096, $true)
    $writer.WriteLine(($Request | ConvertTo-Json -Depth 30 -Compress))
    $writer.Flush()
    $read = $reader.ReadLineAsync()
    if (!$read.Wait($TimeoutMs)) { throw 'Bridge response timed out. Observe before retrying any action.' }
    if (!$read.Result) { throw 'Bridge closed without a response.' }
    $reply = $read.Result | ConvertFrom-Json -Depth 60
    if (!$reply.ok) { throw $reply.error }
    $reply.result
}
finally {
    if ($writer) { $writer.Dispose() }
    if ($reader) { $reader.Dispose() }
    $pipe.Dispose()
}
