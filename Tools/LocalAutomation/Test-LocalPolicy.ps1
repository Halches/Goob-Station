[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$profilePath = Join-Path $repo 'local-profile.json'
if (!(Test-Path -LiteralPath $profilePath)) { return }
$profile = Get-Content -LiteralPath $profilePath -Raw | ConvertFrom-Json
if ($profile.mode -eq 'csharp') { return }
if ($profile.mode -ne 'events') { throw 'Unknown local profile; refusing to launch.' }
$violations = @()
$patterns = @('*.cs', '*.csproj', '*.props', '*.targets', '*.sln', '*.slnx', '*.fs', '*.vb')
foreach ($baseline in $profile.repositories) {
    $path = Join-Path $repo $baseline.path
    $null = & git -C $path cat-file -e "$($baseline.commit)^{commit}"
    if ($LASTEXITCODE) { throw "Missing policy baseline in $path" }
    $changed = @(& git -C $path -c core.quotepath=false diff --name-only $baseline.commit -- @patterns)
    if ($LASTEXITCODE) { throw "Cannot compare policy baseline in $path" }
    $untracked = @(& git -C $path -c core.quotepath=false ls-files --others --exclude-standard -- @patterns)
    if ($LASTEXITCODE) { throw "Cannot inspect untracked files in $path" }
    foreach ($file in @($changed) + @($untracked)) {
        if (!$file) { continue }
        if ($baseline.path -eq '.' -and ($file -like 'Tools/LocalAutomation/*' -or $file -like 'Tools/GmBridge/*' -or $file -like 'Tools/StationAiBridge/*' -or $file -eq 'Directory.Build.targets')) { continue }
        if ($baseline.path -eq 'RobustToolbox' -and $file -eq 'Robust.Client/UserInterface/FileDialogManager.cs') {
            $hookHash = (Get-FileHash -LiteralPath (Join-Path $path $file) -Algorithm SHA256).Hash
            if ($hookHash -eq '139FF84F9916EF1FC55A419CDDD3E00276F7DA672DF7F5678FEF9E7F78BC70EF') { continue }
        }
        $violations += "$($baseline.path)/$file"
    }
}
if ($violations.Count) {
    throw "Events profile forbids game C# and build project changes. Use a task branch/worktree from this base revision. Violations:`n$($violations -join "`n")"
}
Write-Verbose 'Events policy passed: original C# and project files match the pinned developer baseline.'
