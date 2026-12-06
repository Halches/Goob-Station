$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '../Get-GmServerInfoUri.ps1')
$cases = @(
    @('ss14s://game1.station14.ru/void/server', 'https://game1.station14.ru/void/server/info'),
    @('ss14s://game1.station14.ru:8443/void/server/', 'https://game1.station14.ru:8443/void/server/info'),
    @('ss14://127.0.0.1', 'http://127.0.0.1:1212/info'),
    @('ss14://127.0.0.1:12415/fixture', 'http://127.0.0.1:12415/fixture/info')
)
foreach ($case in $cases) {
    $actual = (Get-GmServerInfoUri -Address ([uri]$case[0])).AbsoluteUri
    if ($actual -ne $case[1]) { throw "Wrong metadata address: $($case[0]) -> $actual; expected $($case[1])" }
}
[pscustomobject]@{passed=$true;checks=$cases.Count}
