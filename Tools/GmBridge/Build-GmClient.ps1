[CmdletBinding()]
param([string] $BaseRevision = 'e55c74b7b06a1110ef2f91927e2900e0a7148a8b')
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
Push-Location -LiteralPath $repo
try {
    & (Join-Path $PSScriptRoot 'Apply-GmEngineHook.ps1')
    # The external XAML compile resolves this task at its default output path.
    & dotnet build RobustToolbox/Robust.Client.Injectors -c Release -m:1 -nodeReuse:false -p:UseSharedCompilation=false -v:q
    if ($LASTEXITCODE -ne 0) { throw 'Native XAML build tool preparation failed.' }
    foreach ($project in @('Content.Client', 'Content.Goobstation.Client')) {
        # Native launchauth is compiled only with TOOLS, including in Release.
        & dotnet build $project -c Release --artifacts-path .artifacts/gm-build -m:1 -nodeReuse:false -p:UseSharedCompilation=false -p:EnableGmBridge=true -p:RobustToolsBuild=true "-p:OutputPath=$repo/bin/GmBuild/" -p:AppendTargetFrameworkToOutputPath=false -v:q
        if ($LASTEXITCODE -ne 0) { throw "Client build failed: $project" }
    }
    $destination = Join-Path $repo 'bin/GmClient'
    $null = New-Item -ItemType Directory -Path $destination -Force
    $source = Join-Path $repo 'bin/GmBuild'
    if (!(Test-Path -LiteralPath (Join-Path $source 'Content.Goobstation.Client.dll'))) { throw 'Missing Goob client module in build output.' }
    Get-ChildItem -LiteralPath $source -Force | Where-Object Name -notin @('Content.Client', 'Content.Goobstation.Client', 'Robust.Client', 'Robust.Shared') |
        Copy-Item -Destination $destination -Recurse -Force
    $baseCommit = (& git rev-parse "${BaseRevision}^{commit}").Trim()
    if ($LASTEXITCODE -ne 0) { throw 'BaseRevision must identify the matching upstream content commit.' }
    $engineCommit = (& git -C RobustToolbox rev-parse HEAD).Trim()
    $engineBaseCommit = (& git rev-parse "${baseCommit}:RobustToolbox").Trim()
    $sourceFiles = @(Get-ChildItem -LiteralPath $PSScriptRoot -Recurse -File)
    $sources = $sourceFiles | Where-Object { $_.Extension -in @('.cs', '.targets', '.ps1') -and $_.FullName -notmatch '[\\/](?:bin|obj|\.artifacts)[\\/]' } |
        Sort-Object FullName | ForEach-Object { [ordered]@{ file = [IO.Path]::GetRelativePath($repo, $_.FullName); sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() } }
    $manifest = [ordered]@{
        product = 'Corvax Goob GM client'; apiVersion = 1; builtUtc = [DateTime]::UtcNow.ToString('o')
        contentBaseCommit = $baseCommit; clientWorkCommit = (& git rev-parse HEAD).Trim(); engineCommit = $engineCommit; engineBaseCommit = $engineBaseCommit
        appHostSha256 = (Get-FileHash -LiteralPath (Join-Path $destination 'Content.Client.exe') -Algorithm SHA256).Hash.ToLowerInvariant()
        clientAssemblySha256 = (Get-FileHash -LiteralPath (Join-Path $destination 'Content.Client.dll') -Algorithm SHA256).Hash.ToLowerInvariant()
        robustClientSha256 = (Get-FileHash -LiteralPath (Join-Path $destination 'Robust.Client.dll') -Algorithm SHA256).Hash.ToLowerInvariant()
        nativeFileDialogHookSha256 = (Get-FileHash -LiteralPath (Join-Path $repo 'RobustToolbox/Robust.Client/UserInterface/FileDialogManager.cs') -Algorithm SHA256).Hash.ToLowerInvariant()
        buildTargetsSha256 = (Get-FileHash -LiteralPath (Join-Path $repo 'Directory.Build.targets') -Algorithm SHA256).Hash.ToLowerInvariant()
        sources = @($sources)
    }
    $manifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $destination 'gm-build.json') -Encoding utf8
    [pscustomobject]@{ directory = $destination; executable = Join-Path $destination 'Content.Client.exe'; manifest = Join-Path $destination 'gm-build.json' }
}
finally { Pop-Location }
