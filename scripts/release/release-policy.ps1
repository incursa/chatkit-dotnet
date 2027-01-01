# The comparison build and qualification must agree about the published baseline.
function Get-ChatKitReleaseVersion {
    param([string]$Root)

    $tags = git -C $Root tag --merged HEAD --list 'v*'
    if ($LASTEXITCODE) { throw 'Cannot read merged release tags.' }
    $versions = foreach ($tag in $tags) {
        if ($tag -cmatch '^v((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))$') {
            [version]$Matches[1]
        }
    }
    $versions | Sort-Object -Descending | Select-Object -First 1
}

function Add-ChatKitDeclarations {
    param([Collections.Generic.HashSet[string]]$Api, [string]$Directory, [string[]]$Lines)

    foreach ($entry in $Lines) {
        $line = $entry.Trim()
        if (!$line -or $line.StartsWith('#')) { continue }
        if ($line.StartsWith('*REMOVED*', [StringComparison]::Ordinal)) {
            [void]$Api.Remove("$Directory/$($line.Substring('*REMOVED*'.Length).Trim())")
        }
        else {
            [void]$Api.Add("$Directory/$line")
        }
    }
}

function Get-ChatKitApiBump {
    param([string]$Root, [string]$ProjectsRoot, [version]$Baseline)

    $source = Join-Path $Root $ProjectsRoot
    $projects = @(Get-ChildItem -LiteralPath $source -Recurse -Filter '*.csproj' -File)
    if (!$projects.Count) { throw "No projects under $ProjectsRoot." }
    if (!$Baseline) { throw 'No merged stable release tag. Fetch full history and tags before calculating a version.' }

    # Group declarations by project so moving a line from unshipped to shipped is neutral.
    $previous = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $current = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $tag = "v$Baseline"
    $paths = git -C $Root ls-tree -r --name-only $tag -- $ProjectsRoot
    if ($LASTEXITCODE) { throw "Cannot read $tag." }
    foreach ($path in $paths) {
        if ($path.EndsWith('.csproj') -and $paths -cnotcontains ($path -replace '[^/]+$', 'PublicAPI.Shipped.txt')) {
            throw "Missing API baseline for $path at $tag."
        }
    }

    foreach ($path in $paths) {
        if ($path -cnotmatch '^(.+)/PublicAPI\.(?:Shipped|Unshipped)\.txt$') { continue }
        $directory = $Matches[1]
        $lines = git -C $Root show "$($tag):$path"
        if ($LASTEXITCODE) { throw "Cannot read $path at $tag." }
        Add-ChatKitDeclarations -Api $previous -Directory $directory -Lines $lines
    }

    foreach ($project in $projects) {
        $directory = [IO.Path]::GetRelativePath($Root, $project.DirectoryName).Replace('\', '/')
        $shipped = Join-Path $project.DirectoryName 'PublicAPI.Shipped.txt'
        if (!(Test-Path -LiteralPath $shipped)) { throw "Missing API baseline for $directory." }
        foreach ($file in $shipped, (Join-Path $project.DirectoryName 'PublicAPI.Unshipped.txt')) {
            if (!(Test-Path -LiteralPath $file)) { continue }
            Add-ChatKitDeclarations -Api $current -Directory $directory -Lines (Get-Content -LiteralPath $file -Encoding utf8)
        }
    }

    if (!$previous.IsSubsetOf($current)) { return 'Major' }
    if (!$current.SetEquals($previous)) { return 'Minor' }
    return 'Patch'
}

function Get-ChatKitNextVersion {
    param([version]$Baseline, [ValidateSet('Major', 'Minor', 'Patch')][string]$Bump)

    switch ($Bump) {
        'Major' { [version]::new($Baseline.Major + 1, 0, 0) }
        'Minor' { [version]::new($Baseline.Major, $Baseline.Minor + 1, 0) }
        'Patch' { [version]::new($Baseline.Major, $Baseline.Minor, $Baseline.Build + 1) }
    }
}
