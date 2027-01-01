param(
    [string]$Tag,
    [ValidateSet('Major', 'Minor', 'Patch')]
    [string]$Bump,
    [string]$ProjectsRoot = 'src',
    [string]$FirstReleaseVersion = '1.0.12',
    [string]$SummaryPath = 'artifacts/release/api-versioning-summary.md'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'release-policy.ps1')
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path

if (!$Tag) { $Tag = $env:GITHUB_REF_NAME }
$Tag = $Tag -creplace '^refs/tags/', ''
if ($Tag -cnotmatch '^v((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))$') {
    throw "Tag '$Tag' must follow v<major>.<minor>.<patch>."
}
$version = [version]$Matches[1]
$baseline = Get-ChatKitReleaseVersion -Root $root
$required = Get-ChatKitApiBump -Root $root -ProjectsRoot $ProjectsRoot -Baseline $baseline
$minimum = Get-ChatKitNextVersion -Baseline $baseline -Bump $required
if ($minimum -lt [version]$FirstReleaseVersion) { $minimum = [version]$FirstReleaseVersion }
if ($Bump) {
    $requested = Get-ChatKitNextVersion -Baseline $baseline -Bump $Bump
    if ($requested -gt $minimum) { $minimum = $requested }
}
if ($version -lt $minimum) {
    throw "$Tag is below the minimum version $minimum. Required API bump: $required."
}

$summary = @(
    '# Public API versioning check'
    "Tag: $Tag"
    "Prior tag: v$baseline"
    "Required bump: $required"
    "Minimum version: $minimum"
)
$directory = Split-Path -Parent $SummaryPath
if ($directory) { New-Item -ItemType Directory -Force -Path $directory | Out-Null }
$summary | Set-Content -LiteralPath $SummaryPath -Encoding utf8
Write-Host "Release policy check passed for $Tag. Minimum version: $minimum."
