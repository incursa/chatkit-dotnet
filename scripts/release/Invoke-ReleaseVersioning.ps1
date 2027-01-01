[CmdletBinding()]
param(
    [string]$Version,
    [ValidateSet('Major', 'Minor', 'Patch')]
    [string]$Bump,
    [Alias('DryRun')]
    [switch]$CalculateOnly,
    [string]$ProjectsRoot = 'src',
    [string]$PropsPath = 'Directory.Build.props',
    [string]$FirstReleaseVersion = '1.0.12',
    [switch]$NoCommit,
    [switch]$NoTag,
    [switch]$NoPush
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (!$CalculateOnly -and !($NoCommit -and $NoTag -and $NoPush)) {
    throw 'Local release actions are disabled. Use -CalculateOnly for a preview or -NoCommit -NoTag -NoPush to prepare local props. The release workflow tags verified packages.'
}
if ($Version -and $Bump) { throw 'Specify either -Version or -Bump.' }

. (Join-Path $PSScriptRoot 'release-policy.ps1')
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$props = Join-Path $root $PropsPath
$content = Get-Content -LiteralPath $props -Raw -Encoding utf8
$pattern = '<Version>(\d+\.\d+\.\d+)</Version>'
if ($content -notmatch $pattern) { throw "Missing stable version in $PropsPath." }
$current = [version]$Matches[1]
$baseline = Get-ChatKitReleaseVersion -Root $root
$required = Get-ChatKitApiBump -Root $root -ProjectsRoot $ProjectsRoot -Baseline $baseline
$minimum = Get-ChatKitNextVersion -Baseline $baseline -Bump $required
if ($minimum -lt [version]$FirstReleaseVersion) { $minimum = [version]$FirstReleaseVersion }

if ($Version) {
    if ($Version -cnotmatch '^(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)$') {
        throw 'Expected a stable three-part version.'
    }
    $target = [version]$Version
}
elseif ($Bump) { $target = Get-ChatKitNextVersion -Baseline $baseline -Bump $Bump }
else { $target = $minimum }
if ($target -lt $minimum) { throw "Target version $target is below the minimum version $minimum." }

Write-Host "Current props version: $current"
Write-Host "Prior release tag: v$baseline"
Write-Host "Required bump: $required"
Write-Host "Target release version: $target"
if ($CalculateOnly) {
    Write-Host 'Calculation only; no files will be modified or release actions performed.'
    return
}

if ($current -ne $target) {
    $updated = $content -replace $pattern, "<Version>$target</Version>"
    Set-Content -LiteralPath $props -Value $updated -Encoding utf8 -NoNewline
}
Write-Host "Prepared local version $target. No commits, tags or pushes were made."
