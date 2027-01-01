# Contributing

Thanks for helping improve this library.

- Keep changes focused and reviewable.
- Follow the existing .NET and Razor conventions in the repository.
- Run the relevant tests before opening a pull request.
- Unless a file already carries a different upstream notice, treat contributions as licensed under the repository MIT license.
- No contributor agreement is required for routine pull requests.

For source files, a short header is acceptable when you want explicit authorship and license markers:

```csharp
// Copyright (c) 2026 Incursa
// SPDX-License-Identifier: MIT
```

If you add a header to a `.cshtml` or `.razor` file, use a Razor comment block instead:

```razor
@* Copyright (c) 2026 Incursa
   SPDX-License-Identifier: MIT *@
```

## Release checks

Run `pwsh -File scripts/release/Invoke-ReleaseVersioning.ps1 -CalculateOnly` to preview the next version. The [calculator](scripts/release/Invoke-ReleaseVersioning.ps1) and [qualification check](scripts/release/validate-public-api-versioning.ps1) compare the combined shipped and unshipped API declarations against the highest stable release tag merged into the current revision. Use a full checkout with tags. Additions require a minor increment and removals require a major increment. Moving a declaration between the two lists keeps it in the same baseline.

To prepare [local version properties](Directory.Build.props), pass `-NoCommit -NoTag -NoPush` together. The script rejects legacy commit, tag and push requests. An explicit version or bump must meet the same minimum.

The [main CI build](.github/workflows/ci.yml) uses the merged tag version for its comparison packages so the release planner can compare public APIs with the published binaries. [Qualification](.github/workflows/publish-nuget-packages.yml) builds the selected new version. After central signing and publication review, the [release workflow](.github/workflows/automatic-release.yml) verifies publication before creating the tag and release notes.

Forks and pull requests run read-only CI. Only pushes to protected `main` in the public source repository can supply comparison packages. A rerun of that push can refresh the packages for the scheduled release check. Release planning from CI completion requires the first successful attempt of the current revision. Signing and publication share one central review. Rerunning a release or qualification job cannot request another promotion or create a tag.

Run the [offline workflow checks](scripts/release/test-release-conditions.py) with `python3 -I -B scripts/release/test-release-conditions.py` before changing release conditions.

## Issue and review workflow

See the [contribution workflow](.github/CONTRIBUTION_WORKFLOW.md) for issue scope, branch ownership, verification and review.
